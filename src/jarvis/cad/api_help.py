"""Offline index of SolidWorks' own API help, so Jarvis can look a call up without the internet: hh.exe unpacks the
.chm files, each page becomes an Entry, and the entries go into an SQLite FTS5 index. Never touches SolidWorks."""

from __future__ import annotations

import html
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from jarvis.cad.geometry import CadError

BOM = "\ufeff"

#: Namespace prefixes dropped from the MSHelp:Keyword Term of a page.
_NAMESPACE_PREFIXES = ("solidworks.interop.sldworks.", "solidworks.interop.swconst.")

_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.I | re.S)
_KEYWORD_TAG = re.compile(r"<MSHelp:Keyword\b[^>]*>", re.I)
_KEYWORD_INDEX = re.compile(r"\bIndex\s*=\s*[\"']?([^\"'\s>]+)", re.I)
_KEYWORD_TERM = re.compile(r"\bTerm\s*=\s*[\"']([^\"']*)[\"']", re.I)
_MAINBODY = re.compile(r"<div\b[^>]*\bid\s*=\s*[\"']?mainbody\b[\"']?[^>]*>", re.I)
_H1 = re.compile(r"<h1\b", re.I)
_SYNTAX_CS = re.compile(r"\bid\s*=\s*[\"']?Syntax_CS\b[\"']?", re.I)
_PRE = re.compile(r"<pre\b[^>]*>(.*?)</pre>", re.I | re.S)
_PARAMETERS = re.compile(r"<h4\b[^>]*>\s*Parameters\s*</h4>\s*<DL\b[^>]*>(.*?)</DL>", re.I | re.S)
_PARAMETER_PAIR = re.compile(r"<DT\b[^>]*>(.*?)</DT>\s*<DD\b[^>]*>(.*?)</DD>", re.I | re.S)
_RETURNS = re.compile(r"<h4\b[^>]*>\s*Return\s+Value\s*</h4>(.*?)</div>", re.I | re.S)
_REMARKS = re.compile(r"\bid\s*=\s*[\"']?remarksSection\b[\"']?[^>]*>(.*?)</div>", re.I | re.S)
_ENUM_MEMBERS = re.compile(r"\bid\s*=\s*[\"']?enummembersSection\b[\"']?", re.I)
_MEMBER_ROW = re.compile(
    r"<TD\b[^>]*\bCLASS\s*=\s*[\"']?MemberNameCell[\"']?[^>]*>\s*<strong>(.*?)</strong>\s*</TD>\s*"
    r"<TD\b[^>]*\bCLASS\s*=\s*[\"']?DescriptionCell[\"']?[^>]*>(.*?)</TD>",
    re.I | re.S,
)
_ENUM_VALUE = re.compile(r"^\s*(-?\d+)\s*(?:=\s*(.*))?$")
_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Entry:
    """One reference page of the help, reduced to plain text."""

    name: str  # "IFeatureManager.InsertRib", "swEndConditions_e", "IThreadFeatureData"
    title: str  # the page's <title>, stripped
    summary: str  # the first sentence(s) of the page
    signature: str  # the C# syntax, one line
    params: str  # "Name: description" lines joined by "\n"
    returns: str  # "IFeature", or ""
    remarks: str  # the Remarks section as plain text, or ""
    enums: str  # "swEndCondBlind = 0, ...", or ""


def _text(fragment: str | None) -> str:
    """HTML fragment -> one line of plain text."""
    if not fragment:
        return ""
    text = _TAG.sub(" ", fragment)
    text = html.unescape(text).replace("\xa0", " ")
    return " ".join(text.split())


def _group(pattern: re.Pattern[str], text: str) -> str:
    """First capture group of pattern in text, or ""."""
    match = pattern.search(text)
    return match.group(1) if match else ""


def _mainbody(page: str) -> str:
    """Everything after the opening tag of the mainbody div."""
    match = _MAINBODY.search(page)
    return page[match.end():] if match else page


def _title(page: str) -> str:
    return _text(_group(_TITLE, page))


def _name(page: str, title: str) -> str:
    """The full keyword name of the page, without its namespace prefix."""
    for tag in _KEYWORD_TAG.findall(page):
        index = _KEYWORD_INDEX.search(tag)
        term = _KEYWORD_TERM.search(tag)
        if not term or not index or index.group(1).lower() != "f":
            continue
        name = term.group(1).strip()
        for prefix in _NAMESPACE_PREFIXES:
            if name.lower().startswith(prefix):
                return name[len(prefix):]
        return name
    words = title.split()
    return words[0] if words else ""


def _summary(body: str) -> str:
    """The text of mainbody before its first <h1>."""
    match = _H1.search(body)
    return _text(body[:match.start()] if match else body)


def _signature(page: str) -> str:
    """The C# syntax line, with the padding spaces around the parentheses removed."""
    marker = _SYNTAX_CS.search(page)
    if not marker:
        return ""
    block = _PRE.search(page[marker.end():])
    if not block:
        return ""
    text = _text(block.group(1))
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+,", ",", text)
    return re.sub(r"\s+\)", ")", text)


def _params(body: str) -> str:
    """The Parameters list of mainbody as "Name: description" lines."""
    table = _group(_PARAMETERS, body)
    if not table:
        return ""
    lines = []
    for name, description in _PARAMETER_PAIR.findall(table):
        label, said = _text(name), _text(description)
        if label and said:  # the signature already names it; a bare "Depth:" only takes room
            lines.append(f"{label}: {said}")
    return "\n".join(lines)


def _returns(body: str) -> str:
    return _text(_group(_RETURNS, body))


def _remarks(page: str) -> str:
    return _text(_group(_REMARKS, page))


def _enum_line(name: str, description: str) -> str:
    """One members-table row as "Name = value" or "Name = value (note)"."""
    label = _text(name)
    text = _text(description)
    match = _ENUM_VALUE.match(text)
    if not match:
        return f"{label} = {text}" if text else label
    value, note = match.group(1), (match.group(2) or "").strip()
    return f"{label} = {value} ({note})" if note else f"{label} = {value}"


def _enums(page: str) -> str:
    """The members table of an enumeration page as one line."""
    marker = _ENUM_MEMBERS.search(page)
    if not marker:
        return ""
    rows = _MEMBER_ROW.findall(page[marker.end():])
    return ", ".join(_enum_line(name, description) for name, description in rows)


def extract(page: str) -> Entry | None:
    """Turn one decompiled help page into an Entry, or None for non-reference pages."""
    page = (page or "").lstrip(BOM)
    if not page.strip():
        return None
    title = _title(page)
    signature = _signature(page)
    enums = _enums(page)
    if not signature and not enums:
        return None
    body = _mainbody(page)
    return Entry(
        name=_name(page, title),
        title=title,
        summary=_summary(body),
        signature=signature,
        params=_params(body),
        returns=_returns(body),
        remarks=_remarks(page),
        enums=enums,
    )


def format_entries(entries: list[Entry], max_chars: int = 1500) -> str:
    """Render entries as text blocks, cut to max_chars characters."""
    blocks = []
    for entry in entries:
        lines = [f"{entry.name}: {entry.summary}" if entry.summary else entry.name]
        if entry.signature:
            lines.append(entry.signature)
        lines.extend(line for line in entry.params.split("\n") if line.strip())
        for label, value in (("Returns: ", entry.returns), ("Remarks: ", entry.remarks), ("Values: ", entry.enums)):
            if value:
                lines.append(label + value)
        blocks.append("\n".join(lines))
    text = "\n\n".join(blocks)
    if len(text) > max_chars:
        text = text[: max_chars - 1] + "…"
    return text


# --- the index: build it from the decompiled help, and search it ------------------------------------------------------

_MAKERS = ("IFeatureManager", "ISketchManager", "IModelDocExtension", "IModelDoc2", "IPartDoc")  # calls that make things
_NAME_MATCHES = 3000  # every entry whose name has all the words, for one common word ('feature') too
_COLUMNS = "name, title, words, summary, signature, params, returns, remarks, enums"
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def _words(name: str, enums: str) -> str:
    """What makes 'rib' find 'IFeatureManager.InsertRib': the name lower-cased, whole and split at dots, underscores
    and camel case; the enum member names too, so 'through all' finds the enum."""
    out: list[str] = []
    members = [m.split(" = ")[0] for m in enums.split(", ")] if enums else []
    for word in [name] + members:
        parts = [p for p in re.split(r"\.", word) if p]
        out += [p.lower() for p in parts]
        for p in parts:
            out += [w.lower() for chunk in p.split("_") for w in _CAMEL.findall(chunk)]
    return " ".join(dict.fromkeys(out))


def build(chms: list[Path], db: Path, decompile: Callable[[Path, Path], None], scratch: Path) -> int:
    """Decompile each help file into `scratch`, extract every page and write a new FTS5 index, swapped in whole over
    `db` at the end so the old one stays usable meanwhile. Returns the number of entries written."""
    tmp = db.with_name(db.name + ".tmp")
    db.parent.mkdir(parents=True, exist_ok=True)
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    count = 0
    try:
        con.execute(f"CREATE VIRTUAL TABLE entries USING fts5({_COLUMNS})")
        for chm in chms:
            sub = scratch / chm.stem
            decompile(chm, sub)
            for page in sorted(p for p in sub.rglob("*") if p.suffix.lower() in (".htm", ".html")):
                e = extract(page.read_text(encoding="utf-8-sig", errors="replace"))
                if e is None:
                    continue
                con.execute(f"INSERT INTO entries ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (e.name, e.title, _words(e.name, e.enums), e.summary, e.signature, e.params, e.returns,
                             e.remarks, e.enums))
                count += 1
        con.commit()
    finally:
        con.close()
    if not count:  # hh.exe can quietly write nothing; an empty index would never be rebuilt (final review)
        tmp.unlink(missing_ok=True)
        raise CadError("I found no pages in SolidWorks' help files, sir; Windows may have blocked hh.exe.")
    os.replace(tmp, db)
    return count


def search(db: Path, query: str, limit: int = 3) -> list[Entry]:
    """The `limit` best entries for `query`: its words whole in a name first, then all of them anywhere, then any;
    an entry named exactly like the query goes first."""
    words = re.findall(r"\w+", query.lower())
    if not db.exists() or not words:
        return []
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            rows: list = []
            seen: set = set()
            # whole words in the name's parts first ('rib' is InsertRib before a page that mentions ribs), then
            # every word anywhere, then any word; every name match is weighed (live: 139 names say hole wizard,
            # and the current HoleWizard5 wasn't in bm25's first 120)
            for match, most in (("words : (" + " AND ".join(f'"{w}"' for w in words) + ")", _NAME_MATCHES),
                                (" AND ".join(f'"{w}"*' for w in words), limit * 40),
                                (" OR ".join(f'"{w}"*' for w in words), limit * 40)):
                for row in con.execute(
                        "SELECT name, title, summary, signature, params, returns, remarks, enums FROM entries "
                        "WHERE entries MATCH ? ORDER BY bm25(entries, 10.0, 5.0, 8.0, 2.0, 1.0, 1.0, 0.5, 1.0, "
                        "2.0) LIMIT ?", (match, most)):
                    if row[0] not in seen:
                        seen.add(row[0])
                        rows.append(row)
                if len(rows) >= limit * 5:
                    break
        finally:
            con.close()
    except sqlite3.Error:
        return []
    want = "".join(query.split()).lower()

    def rank(e: Entry) -> tuple[bool, bool, int, int]:
        last = e.name.rsplit(".", 1)[-1]
        tier = (0 if last.lower() == want else
                1 if set(words) <= set(_words(last, "").split()) else
                2 if set(words) <= set(_words(e.name, "").split()) else 3)
        maker = 0 < tier < 3 and e.name.split(".", 1)[0] in _MAKERS  # only among name matches
        # among name matches a current call beats an obsolete one, even of the exact name (live: "hole wizard"
        # found the obsolete IModelDoc.HoleWizard before IFeatureManager.HoleWizard5)
        return (tier == 3, e.summary.lower().startswith("obsolete"), tier, 0 if maker else 1)

    entries = sorted((Entry(*row) for row in rows), key=rank)  # stable: bm25 order within a rank
    return entries[:limit]


def hh_decompile(chm: Path, out: Path) -> None:
    """Unpack a .chm with Windows' hh.exe. hh.exe silently writes nothing when the file's path has spaces in it
    (seen live), so it works on a copy in a fresh temp folder."""
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_chm_"))
    try:
        copy = tmp / "source.chm"
        shutil.copyfile(chm, copy)
        out.mkdir(parents=True, exist_ok=True)
        hh = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "hh.exe")
        subprocess.run([hh, "-decompile", str(out), str(copy)], check=False, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
