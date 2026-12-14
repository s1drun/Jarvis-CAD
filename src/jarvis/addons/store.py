"""The store of own tools and skills: the folders, the on/off state in addons.json, and one snapshot of what is live.

Nothing here runs an owner's file: files are read with `files.parse_tool` / `files.parse_skill` (ast only), and a
call goes to `runner.run_call`, which runs it in its own process. An item is live only while addons.json holds the
SHA-256 of its exact bytes, so any change on disk takes it out of use at the next reload (section 5.6)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

from jarvis.addons import files
from jarvis.addons import runner as runner_module
from jarvis.addons.files import (CALL_S, CHANGED_SINCE, FILE_BYTES, KINDS, MAX_DRAFTS, MAX_FILES, MAX_SKILLS_ON,
                                 MAX_TOOLS_ON, NO_SUCH_SKILL, OWN_PREFIX, REMOVED_KEEP, REPLY_CHARS, REPLY_CHARS_LOCAL,
                                 SKILL_ALREADY_LOADED, SKILL_BODY_CHARS, SKILL_LINES_CHARS, SKILL_LOADED,
                                 SKILL_SWITCHED_OFF, SKILL_TEMPLATE, SKILLS_ARE, START_WAIT_S, SUFFIX, TOOL_SWITCHED_OFF,
                                 TOOL_TEMPLATE, TOOLS_JSON_CHARS, USE_SKILL, WORD, decl_chars, name_ok, read_capped,
                                 skill_key, skill_line)
from jarvis.tools.outcome import Changed

log = logging.getLogger(__name__)

STATE_FILE = "addons.json"
REMOVED = "addons_removed"
ORIGINS = ("owner", "jarvis", "found")
NOTICE = "The on/off list was damaged and was kept as addons.json.bad; everything is switched off."
UNREAD_NOTICE = "Jarvis couldn't read the on/off list. Press Reload."
CANT_SHOW = ("Jarvis can't show {name}, so it won't write over it, sir. Fix it in an editor on the PC, or delete it "
             "here and start again.")
_HEX = frozenset("0123456789abcdef")
LIMITS = {"tools_on": MAX_TOOLS_ON, "tools_chars": TOOLS_JSON_CHARS, "skills_on": MAX_SKILLS_ON,
          "skill_lines_chars": SKILL_LINES_CHARS, "skill_chars": SKILL_BODY_CHARS}


@dataclass(frozen=True)
class OwnTool:
    name: str
    decl: dict
    params: tuple
    changes_things: bool
    source: str  # the exact hashed text (decoded); the child compiles this, never the file on disk
    sha256: str
    path: Path


@dataclass(frozen=True)
class Skill:
    name: str
    key: str
    description: str
    body: str
    sha256: str


@dataclass(frozen=True)
class Snapshot:
    tools: Mapping[str, OwnTool]  # live tools by name; source is the exact hashed text
    skills: Mapping[str, Skill]  # live skills by key
    offered: tuple[dict, ...]  # USE_SKILL if any skill is live, then each tool_dict by name
    skill_lines: tuple[tuple[str, str], ...]  # (name, description) by name, for the system prompt
    live: frozenset[tuple[str, str, str]]  # (kind, name, sha256) of everything live


EMPTY = Snapshot(MappingProxyType({}), MappingProxyType({}), (), (), frozenset())


class NoSuchItem(LookupError):
    """There is no such tool or skill; its str() is the sentence ("There is no tool called x, sir.")."""


class Conflict(Exception):
    """The request clashes with what is on disk now; its str() is the sentence (the web layer answers 409)."""


def _sha(data: bytes | None) -> str:
    return hashlib.sha256(data).hexdigest() if data is not None else ""


def _no_such(kind: str, name: object) -> NoSuchItem:
    return NoSuchItem(f"There is no {WORD.get(kind, 'item')} called {name}, sir.")


def _valid_record(value: object) -> bool:
    if not isinstance(value, dict) or set(value) != {"on", "origin", "made", "asked"}:
        return False
    on = value.get("on")
    made = value.get("made")
    asked = value.get("asked")
    return (
        (on is None or (isinstance(on, str) and len(on) == 64 and set(on) <= _HEX))
        and value.get("origin") in ORIGINS
        and isinstance(made, (int, float)) and not isinstance(made, bool)
        and (asked is None or isinstance(asked, str))
    )


def _valid_state(state: object) -> bool:
    if not isinstance(state, dict) or state.get("version") != 1 or set(state) - {"version", *KINDS}:
        return False
    for kind in KINDS:
        records = state.get(kind, {})
        if not isinstance(records, dict):
            return False
        for name, value in records.items():
            if not name_ok(kind, name) or not _valid_record(value):
                return False
    return True


@dataclass
class _Read:
    """One file as read at a reload: its row's facts and, when it is not broken, what a live item needs."""
    kind: str
    name: str
    problems: list
    warnings: list
    sha256: str
    modified: float
    info: object = None  # files.ToolInfo / files.SkillInfo, None when the read itself failed
    data: bytes | None = None  # the bytes read (None when over the cap or the read failed); only for showing them


class Addons:
    def __init__(self, data_dir: Path, *, runner: Callable | None = None,
                 opener: Callable[[Path], None] | None = None, clock: Callable[[], float] = time.time):
        self._runner = runner
        self._opener = opener
        self._clock = clock
        self._lock = threading.Lock()
        self._test_lock = threading.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._records: dict[str, dict[str, dict]] = {"tools": {}, "skills": {}}
        self._notice: str | None = None
        self._snapshot: Snapshot = EMPTY
        self._view: dict = {}
        self._compare: tuple | None = None
        self._state_known = False  # a reload has read addons.json (or found it missing or damaged) and both folders
        self.version = 1
        for kind in KINDS:
            try:
                (Path(data_dir) / kind).mkdir(parents=True, exist_ok=True)
            except OSError as e:
                log.error("could not make the %s folder under %s: %s", kind, data_dir, e)
        self.root = _real_root(Path(data_dir))
        self._view = self._build_view([], [], {"tools": 0, "skills": 0}, [])
        try:
            self.reload()
        except Exception:  # reload never raises; this is the last guard of a constructor that must not either
            log.exception("could not read own tools and skills")

    # ---- reading ----------------------------------------------------------------------------------------------

    def snapshot(self) -> Snapshot:
        return self._snapshot

    def view(self) -> dict:
        return dict(self._view)

    def add_listener(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def reload(self) -> None:
        with self._lock:
            changed = self._reload_locked()
        if changed:
            self._tell()

    def item(self, kind: str, name: str) -> dict:
        path = self._path(kind, name)
        read = self._read_one(kind, name, path, self._stems(kind) if kind == "skills" else ())
        return self._item_of(read)

    # ---- writing (section 7) ----------------------------------------------------------------------------------

    def save(self, kind: str, name: str, text: str, *, new: bool, sha256_before: str | None,
             in_window: bool = False) -> dict:
        """Write the whole text of an item (UTF-8, \\n line ends). It is always left off; the item is returned."""
        self._check(kind, name)
        try:
            data = _lf(text).encode("utf-8")
        except UnicodeEncodeError as e:  # a lone surrogate (half of an emoji) from the page's JSON
            raise ValueError(f"It wasn't saved, sir: the text has a broken character in it "
                             f"(U+{ord(e.object[e.start]):04X}). Remove it and save again.") from None
        with self._lock:
            if new:
                if self._taken(kind, name, records=False):
                    raise Conflict(f"There is already a {WORD[kind]} called {name}, sir.")
                path = self._folder(kind) / (name + SUFFIX[kind])
            else:
                path = self._path(kind, name)
                current = read_capped(path)
                if files.decode(current)[0] is None:  # the owner was never shown these bytes: never replace them
                    raise ValueError(CANT_SHOW.format(name=name))
                if sha256_before != _sha(current):
                    raise Conflict(CHANGED_SINCE.format(name=name))
            if len(data) > FILE_BYTES:
                raise ValueError("It wasn't saved, sir: the file is over 50,000 bytes.")
            records = self._copy_records()
            if new:
                records[kind].pop(name, None)  # a record of a file that is gone is never inherited
                if in_window:
                    records[kind][name] = {"on": None, "origin": "owner", "made": self._clock(), "asked": None}
            elif records[kind].get(name) is not None:
                records[kind][name]["on"] = None
            self._commit_file(path, data, records if records != self._records else None)
            changed = self._reload_locked()
        if changed:
            self._tell()
        return self.item(kind, name)

    def switch_on(self, kind: str, name: str, sha256: str, *, in_window: bool = False) -> dict:
        """Switch on exactly the bytes whose hash the caller was shown; the row is returned."""
        with self._lock:
            path = self._path(kind, name)
            read = self._read_one(kind, name, path, self._stems(kind) if kind == "skills" else ())
            if read.sha256 != sha256 or not read.sha256:
                raise Conflict(CHANGED_SINCE.format(name=name))
            if read.problems:
                raise ValueError(f"{name} is broken, sir: {read.problems[0]}")
            self._check_caps(read)
            records = self._copy_records()
            record = records[kind].get(name)
            if record is None:
                record = {"on": None, "origin": "found", "made": self._clock(), "asked": None}
                records[kind][name] = record
            record["on"] = read.sha256
            if in_window:
                record["origin"] = "owner"
            self._write_state(records)
            self._records = records
            changed = self._reload_locked()
        if changed:
            self._tell()
        return self._row_now(kind, name)

    def switch_off(self, kind: str, name: str) -> dict:
        """`on` set to null, also when already off; an item without a record gets none. The row is returned."""
        with self._lock:
            self._path(kind, name)
            records = self._copy_records()
            record = records[kind].get(name)
            if record is not None and record["on"] is not None:
                record["on"] = None
                self._write_state(records)
                self._records = records
            changed = self._reload_locked()
        if changed:
            self._tell()
        return self._row_now(kind, name)

    def delete(self, kind: str, name: str) -> Path:
        """Move the file into addons_removed under a time-stamped name and drop its record; where it went."""
        with self._lock:
            path = self._path(kind, name)
            removed = self.root / REMOVED
            removed.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self._clock()))
            suffix = SUFFIX[kind]
            target = removed / f"{stamp} {name}{suffix}"
            number = 2
            while os.path.lexists(target):
                target = removed / f"{stamp} {name} {number}{suffix}"
                number += 1
            os.replace(path, target)
            records = self._copy_records()
            if records[kind].pop(name, None) is not None:
                try:
                    self._write_state(records)
                    self._records = records
                except OSError as e:  # the file is gone, so the next reload drops the record again
                    log.warning("could not drop the record of the deleted %s: %s", name, e)
            self._prune(removed)
            changed = self._reload_locked()
        if changed:
            self._tell()
        return target

    # ---- calls (sections 8.1, 8.6 and 9.3) --------------------------------------------------------------------

    def call(self, name: str, args: dict, turn) -> str:
        """use_skill, draft_tool, draft_skill or my_<n>, for the turn whose snapshot is `turn.addons` (None reads as
        EMPTY). Own-tool refusals are returned as text; only the drafts' ValueError propagates."""
        if turn is None:
            turn = _NO_TURN
        snap = getattr(turn, "addons", None) or EMPTY
        args = args if isinstance(args, dict) else {}
        if name == "use_skill":
            return self._use_skill(snap, args.get("name"), turn)
        if name == "draft_tool":
            return self.draft_tool(_arg(args, "name"), _arg(args, "source"), asked=turn.asked)
        if name == "draft_skill":
            return self.draft_skill(_arg(args, "name"), _arg(args, "description"), _arg(args, "instructions"),
                                    asked=turn.asked)
        if not name.startswith(OWN_PREFIX):
            return f"Unknown tool: {name}"
        short = name[len(OWN_PREFIX):]
        tool = snap.tools.get(short)
        if tool is None:
            return f"Unknown tool: {name}"
        with self._lock:
            current = self._snapshot.tools.get(short)
            if current is None or current.sha256 != tool.sha256:
                return TOOL_SWITCHED_OFF
        try:
            coerced = runner_module.coerce(tool.params, args, name)
        except ValueError as e:
            return str(e)
        run = self._runner or runner_module.run_call
        result = run(tool, coerced, work=self.root / "tool_data" / short, stop=turn.stop,
                     deadline_s=turn.seconds_left, reply_chars=REPLY_CHARS_LOCAL if turn.local else REPLY_CHARS)
        log.info("own tool %s: %s in %.2f s", short, _outcome_kind(result, name), result.seconds)
        return result.text

    def test_run(self, name: str, sha256: str, args: dict) -> dict:
        """Run exactly the saved bytes whose hash the page was shown, in any state; saves and switches nothing."""
        if not name_ok("tools", name):
            raise _no_such("tools", name)
        if not self._test_lock.acquire(blocking=False):
            raise Conflict("A test run is already going, sir.")
        try:
            with self._lock:
                path = self._path("tools", name)
                read = self._read_one("tools", name, path, ())
                if read.sha256 != sha256 or not read.sha256:
                    raise Conflict(CHANGED_SINCE.format(name=name))
                if read.problems:
                    raise ValueError(f"It can't run, sir: {read.problems[0]}")
                tool = self._own_tool(read)
            called = OWN_PREFIX + name
            try:
                coerced = runner_module.coerce(tool.params, args if isinstance(args, dict) else {}, called)
            except ValueError as e:
                return {"ok": False, "text": str(e), "printed": "", "error": str(e), "traceback": None,
                        "seconds": 0.0}
            run = self._runner or runner_module.run_call
            result = run(tool, coerced, work=self.root / "tool_data" / name, stop=None,
                         deadline_s=START_WAIT_S + CALL_S, reply_chars=REPLY_CHARS)
            log.info("own tool %s (test run): %s in %.2f s", name, _outcome_kind(result, called), result.seconds)
            return {"ok": result.ok, "text": str(result.text), "printed": result.printed, "error": result.error,
                    "traceback": result.traceback, "seconds": result.seconds}
        finally:
            self._test_lock.release()

    def _use_skill(self, snap: Snapshot, asked, turn) -> str:
        wanted = "" if asked is None else str(asked)
        skill = snap.skills.get(skill_key(wanted.strip()))
        if skill is None:
            names = sorted(s.name for s in snap.skills.values())
            return NO_SUCH_SKILL.format(name=wanted) + (SKILLS_ARE.format(names=", ".join(names)) if names else "")
        current = self._snapshot.skills.get(skill.key)
        if current is None or current.sha256 != skill.sha256:
            return SKILL_SWITCHED_OFF.format(name=skill.name)
        loaded = getattr(turn, "loaded_skills", None)
        if loaded is None:
            loaded = set()
        if skill.key in loaded:
            return SKILL_ALREADY_LOADED.format(name=skill.name)
        loaded.add(skill.key)
        return SKILL_LOADED.format(name=skill.name) + skill.body

    # ---- drafts from the model (section 10.2) -----------------------------------------------------------------

    def draft_tool(self, name: str, source: str, *, asked: str) -> Changed:
        """Save a new, switched-off draft tool, or raise ValueError with the sentence the model gets."""
        with self._lock:
            self._draft_checks("tools", name)
            source = _lf(source)
            info = files.parse_tool(name, source.encode("utf-8", "surrogatepass"))
            if info.problems:
                raise ValueError(_fix_these("draft_tool", info.problems))
            house = next((hit for hit in info.hits if hit.kind == "house"), None)
            if house is not None:
                raise ValueError(f"Nothing was saved: {house.word} on line {house.line} looks like shutting down, "
                                 "restarting or sleeping the PC, or typing for the user. Remove it and call "
                                 "draft_tool again, or tell the user you can't make that one.")
            hidden = next((hit for hit in info.hits if hit.kind == "hidden"), None)
            if hidden is not None:
                raise ValueError(f"Nothing was saved: tools you draft may not use {hidden.word} (line {hidden.line}), "
                                 "because the user couldn't see what it runs. Write it out plainly and call "
                                 "draft_tool again.")
            far = files.far_right_lines(source, long_lines=True, added=True)  # a draft's gaps are added up
            if far:
                raise ValueError(_far_refusal(files.lines_phrase(far)) + " Write each statement on its own line, keep lines under "
                                 "200 characters, leave no long gaps inside a line, and call draft_tool again.")
            self._save_draft("tools", name, source.encode("utf-8"), asked)
            changed = self._reload_locked()
        if changed:
            self._tell()
        return Changed(f"Saved the draft tool {name}, switched off. Tell the user in one sentence that it waits under "
                       "Tools & skills for them to read, test and switch on in Jarvis's window on the PC.")

    def draft_skill(self, name: str, description: str, instructions: str, *, asked: str) -> Changed:
        """Save a new, switched-off draft skill, or raise ValueError with the sentence the model gets."""
        with self._lock:
            self._draft_checks("skills", name)
            description = description.strip()
            if "\n" in description or "\r" in description or len(description) > 200:
                raise ValueError("The description must be one line of at most 200 characters. Fix it and call "
                                 "draft_skill again.")
            text = f"---\ndescription: {description}\n---\n{_lf(instructions)}\n"
            info = files.parse_skill(name, text.encode("utf-8", "surrogatepass"))
            if info.problems:
                raise ValueError(_fix_these("draft_skill", info.problems))
            far = files.far_right_lines(text, long_lines=False, added=True)
            if far:
                raise ValueError(_far_refusal(files.lines_phrase(far)) + " Leave no long gaps inside a line and call "
                                 "draft_skill again.")
            for number, line in enumerate(_lf(instructions).split("\n"), 1):
                if len(line) > files.SKILL_DRAFT_LINE_CHARS:
                    raise ValueError(f"Nothing was saved: line {number} of the instructions is over "
                                     f"{files.SKILL_DRAFT_LINE_CHARS} characters. Write short lines, at most 72 "
                                     "characters each, and call draft_skill again.")
            self._save_draft("skills", name, text.encode("utf-8"), asked)
            changed = self._reload_locked()
        if changed:
            self._tell()
        return Changed(f"Saved the draft skill {name}, switched off. Tell the user in one sentence that it waits "
                       "under Tools & skills for them to read and switch on.")

    def _draft_checks(self, kind: str, name: str) -> None:
        """Steps 1-3 of section 10.2: the name, a name taken (case-folded files and any record), ten drafts."""
        if not isinstance(name, str) or not name_ok(kind, name):
            rule = "digits and underscores" if kind == "tools" else "digits, underscores and hyphens"
            raise ValueError(f"That name won't do: use lowercase letters, {rule}, 2 to 40 long, starting with a "
                             "letter.")
        if self._taken(kind, name, records=True):
            raise ValueError(f"There is already a {WORD[kind]} called {name}. Pick a new name and call "
                             f"draft_{WORD[kind]} again.")
        drafts = sum(1 for k in KINDS for r in self._view.get(k, []) if r["state"] == "draft")
        if drafts >= MAX_DRAFTS:
            raise ValueError("Ten drafts are already waiting for the user. Ask them to look at those under Tools & "
                             "skills first.")

    def _save_draft(self, kind: str, name: str, data: bytes, asked: str) -> None:
        records = self._copy_records()
        records[kind][name] = {"on": None, "origin": "jarvis", "made": self._clock(), "asked": _whole(str(asked)[:300])}
        self._commit_file(self._folder(kind) / (name + SUFFIX[kind]), data, records)

    def open_folder(self, kind: str) -> None:
        folders = {"tools": self.root / "tools", "skills": self.root / "skills", "removed": self.root / REMOVED}
        if kind not in folders:
            raise ValueError(f"There is no folder called {kind}.")
        folder = folders[kind]
        folder.mkdir(parents=True, exist_ok=True)
        opener = self._opener or os.startfile
        opener(Path(os.path.realpath(folder)))

    # ---- internals --------------------------------------------------------------------------------------------

    def _check(self, kind: str, name: str) -> None:
        if kind not in KINDS or not name_ok(kind, name):
            raise _no_such(kind, name)

    def _copy_records(self) -> dict[str, dict[str, dict]]:
        return {kind: {n: dict(r) for n, r in self._records[kind].items()} for kind in KINDS}

    def _taken(self, kind: str, name: str, *, records: bool) -> bool:
        """A file whose case-folded stem (skills: key) equals the name's, or with `records` a record of it. NTFS
        would let abc.py overwrite ABC.py, so case never makes a name new."""
        def same(stem: str) -> str:
            stem = stem.casefold()
            return skill_key(stem) if kind == "skills" else stem

        want = same(name)
        suffix = SUFFIX[kind]
        try:
            names = os.listdir(self._folder(kind))
        except OSError:
            names = []
        if any(entry.casefold().endswith(suffix) and same(entry[: -len(suffix)]) == want for entry in names):
            return True
        return records and any(same(other) == want for other in self._records[kind])

    def _check_caps(self, read: _Read) -> None:
        """ValueError when switching `read` on would pass a cap of section 5.5."""
        snap = self._snapshot
        if read.kind == "tools":
            others = [tool for tool in snap.tools.values() if tool.name != read.name]
            if len(others) + 1 > MAX_TOOLS_ON:
                raise ValueError("Ten own tools are on already, sir. Switch one off first.")
            n = sum(decl_chars(tool.decl) for tool in others) + decl_chars(read.info.decl)
            if n > TOOLS_JSON_CHARS:
                raise ValueError(f"With {read.name} on, own tools would add {n:,} characters to every request; the "
                                 "most is 6,000. Switch one off or shorten a description.")
            return
        others = [skill for skill in snap.skills.values() if skill.name != read.name]
        if len(others) + 1 > MAX_SKILLS_ON:
            raise ValueError("Fifteen skills are on already, sir. Switch one off first.")
        n = (sum(len(skill_line(skill.name, skill.description)) for skill in others)
             + len(skill_line(read.name, read.info.description)))
        if n > SKILL_LINES_CHARS:
            raise ValueError(f"With {read.name} on, the skills list would be {n:,} characters; the most is 4,000. "
                             "Switch one off or shorten a description.")

    def _commit_file(self, path: Path, data: bytes, records: dict | None) -> None:
        """Write an item file and, when given, the records, so that a refused write changes neither: the item's
        .tmp is written first, then addons.json, then the item is put in place (addons.json put back if that fails).
        Called with the lock held; raises the OSError."""
        tmp = path.with_name("." + path.name + ".tmp")
        path.parent.mkdir(parents=True, exist_ok=True)  # a folder that was taken away is made when written into
        try:
            with open(tmp, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            if records is not None:
                self._write_state(records)
            try:
                os.replace(tmp, path)
            except BaseException:
                if records is not None:
                    try:
                        self._write_state(self._records)
                    except OSError as e:
                        log.error("could not put %s back after a failed save: %s", STATE_FILE, e)
                raise
        except BaseException:
            try:
                _discard(tmp, root=self.root)
            except (OSError, ValueError) as e:  # the failed write's own error is the one raised
                log.warning("could not remove %s: %s", tmp, e)
            raise
        if records is not None:
            self._records = records

    def _prune(self, removed: Path) -> None:
        try:
            names = sorted(e.name for e in os.scandir(removed) if e.is_file(follow_symlinks=False))
        except OSError as e:
            log.warning("could not list %s: %s", removed, e)
            return
        for old in names[: max(0, len(names) - REMOVED_KEEP)]:
            try:
                _discard(removed / old, root=self.root)
            except (OSError, ValueError) as e:  # housekeeping never fails the delete it follows
                log.warning("could not remove %s: %s", old, e)

    def _row_now(self, kind: str, name: str) -> dict:
        for found in self._view.get(kind, []):
            if found["name"] == name:
                return dict(found)
        raise _no_such(kind, name)

    def _tell(self) -> None:
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                log.exception("an add-ons listener failed")

    def _folder(self, kind: str) -> Path:
        return self.root / kind

    def _path(self, kind: str, name: str) -> Path:
        """The item's file, exactly as named (NTFS would also open ABC.py for abc); NoSuchItem otherwise."""
        if kind not in KINDS or not name_ok(kind, name):
            raise _no_such(kind, name)
        file_name = name + SUFFIX[kind]
        try:
            present = file_name in os.listdir(self._folder(kind))
        except OSError:
            present = False
        path = self._folder(kind) / file_name
        if not present or not path.is_file():
            raise _no_such(kind, name)
        return path

    def _listing(self, kind: str) -> tuple[list[str], int, list[str]]:
        """(stems read, number skipped, names ignored) of one folder, in name order (section 5.1). Any OSError is
        raised, a missing folder's FileNotFoundError too: a folder that could not be read is not a folder of nothing."""
        with os.scandir(self._folder(kind)) as it:
            entries = sorted(it, key=lambda e: e.name)
        stems: list[str] = []
        skipped = 0
        ignored: list[str] = []
        suffix = SUFFIX[kind]
        for entry in entries:
            if entry.name.startswith((".", "_")):
                continue
            try:
                regular = entry.is_file(follow_symlinks=False)
            except OSError:
                regular = False
            if regular and entry.name.endswith(suffix) and len(entry.name) > len(suffix):
                if len(stems) < MAX_FILES:
                    stems.append(entry.name[: -len(suffix)])
                else:
                    skipped += 1
            else:
                ignored.append(entry.name)
        return stems, skipped, ignored

    def _stems(self, kind: str) -> list[str]:
        try:
            return self._listing(kind)[0]
        except OSError:
            return []

    def _read_one(self, kind: str, name: str, path: Path, stems) -> _Read:
        """One read of one file; any exception makes it broken with one sentence (section 6, last sentence)."""
        try:
            modified = float(path.stat().st_mtime)
            data = read_capped(path)
            sha = _sha(data)
            if kind == "tools":
                info = files.parse_tool(name, data)
            else:
                info = files.parse_skill(name, data)
            problems = list(info.problems)
            if kind == "skills":
                key = skill_key(name)
                for other in stems:
                    if other == name:
                        break
                    if skill_key(other) == key:
                        problems.append(f"Another skill, {other}, has the same name apart from - and _.")
                        break
            return _Read(kind, name, problems, list(info.warnings), sha, modified, info, data)
        except Exception as e:
            log.exception("could not read the own %s %s", WORD.get(kind, "item"), name)
            return _Read(kind, name, [f"Jarvis couldn't read this file ({type(e).__name__})."], [], "", 0.0, None)

    def _read_state(self) -> dict[str, dict[str, dict]]:
        path = self.root / STATE_FILE
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return {"tools": {}, "skills": {}}
        # any other OSError (a sharing violation from a virus scanner or a backup) is raised: the reload is then
        # skipped and the records, rows and snapshot of the last good read are kept
        try:
            state = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            state = None
        if not _valid_state(state):
            log.warning("%s is damaged; it is kept as %s.bad and everything is off", path, STATE_FILE)
            try:
                os.replace(path, path.with_name(STATE_FILE + ".bad"))
            except OSError as e:
                log.error("could not keep the damaged %s: %s", path, e)
            self._notice = NOTICE
            return {"tools": {}, "skills": {}}
        return {kind: {name: dict(value) for name, value in state.get(kind, {}).items()} for kind in KINDS}

    def _write_state(self, records: dict[str, dict[str, dict]]) -> None:
        """Atomic: .addons.json.tmp, flush, fsync, os.replace. Raises OSError; the .tmp is then discarded."""
        if not self._state_known:  # never replace a file that could not be read with records that never held it
            raise OSError(f"{STATE_FILE} could not be read, so it is not written over")
        state = {"version": 1, "tools": records["tools"], "skills": records["skills"]}
        self._write_atomic(self.root / STATE_FILE, json.dumps(state, ensure_ascii=False, indent=1).encode("utf-8"))
        if self._notice == NOTICE:  # a new list now stands in for the damaged one, so "everything is off" is old news
            self._notice = None

    def _write_atomic(self, path: Path, data: bytes) -> None:
        tmp = path.with_name("." + path.name + ".tmp")
        try:
            with open(tmp, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                _discard(tmp, root=self.root)
            except (OSError, ValueError) as e:  # the failed write's own error is the one raised
                log.warning("could not remove %s: %s", tmp, e)
            raise

    @staticmethod
    def _state_of(read: _Read, record: dict | None) -> str:
        """The state before the caps (section 5.6); "on" here means the hash matches."""
        on = record.get("on") if record else None
        origin = record.get("origin") if record else "found"
        if read.problems:
            return "broken"
        if on is not None and on == read.sha256:
            return "on"
        if on is not None:
            return "changed"
        if origin == "jarvis":
            return "draft"
        if origin == "found":
            return "found"
        return "off"

    def _reload_locked(self) -> bool:
        """Read everything again; swap rows and snapshot if they differ. Called with the lock held. Never raises."""
        try:
            return self._reload_inner()
        except Exception:
            log.exception("could not reload own tools and skills")
            return False

    def _reload_inner(self) -> bool:
        try:
            records = self._read_state()
        except OSError:
            if not self._state_known:  # nothing was read yet, so the empty lists need a sentence
                self._notice = UNREAD_NOTICE
                self._view = {**self._view, "notice": UNREAD_NOTICE}
            raise
        if self._notice == UNREAD_NOTICE:
            self._notice = None
        reads: dict[str, list[_Read]] = {}
        skipped: dict[str, int] = {}
        ignored: list[str] = []
        present: dict[str, set[str]] = {}
        for kind in KINDS:
            try:
                stems, skipped[kind], kind_ignored = self._listing(kind)
            except FileNotFoundError:  # away for a while (a rename, a sync tool): its records are kept until it is
                # back, and no empty folder is made in its place, so it can be renamed back (a save makes it)
                log.warning("the %s folder is missing; its records are kept", kind)
                stems, skipped[kind], kind_ignored = [], 0, []
                present[kind] = set(records[kind])
            else:
                present[kind] = set(stems)
            ignored.extend(kind_ignored)
            reads[kind] = [self._read_one(kind, stem, self._folder(kind) / (stem + SUFFIX[kind]), stems)
                           for stem in stems]
        if skipped.get("tools") or skipped.get("skills"):
            for kind in KINDS:  # a skipped file still exists: its record is kept
                present[kind] |= self._all_stems(kind)
        self._state_known = True  # set only once the state and both folders were read, just before _records

        gone = {kind: [name for name in records[kind] if name not in present[kind]] for kind in KINDS}
        if any(gone.values()):
            kept = {kind: {n: r for n, r in records[kind].items() if n not in gone[kind]} for kind in KINDS}
            try:
                self._write_state(kept)
                records = kept
            except OSError as e:
                log.warning("could not drop the records of removed files from %s: %s", STATE_FILE, e)
        self._records = records

        rows: dict[str, list[dict]] = {}
        tools: dict[str, OwnTool] = {}
        skills: dict[str, Skill] = {}
        tool_chars = 0
        line_chars = 0
        full = {"tools": False, "skills": False}  # past a cap, the first by name stay on and every later one is off
        capped: list[tuple[str, str]] = []  # their switch-on is cleared, so "off" stays true until a new one
        for kind in KINDS:
            rows[kind] = []
            for read in reads[kind]:
                record = records[kind].get(read.name)
                state = self._state_of(read, record)
                if state == "on" and kind == "tools":
                    size = decl_chars(read.info.decl)
                    full[kind] = full[kind] or len(tools) >= MAX_TOOLS_ON or tool_chars + size > TOOLS_JSON_CHARS
                    if not full[kind]:
                        tool_chars += size
                        tools[read.name] = self._own_tool(read)
                    else:
                        state = "off"
                        capped.append((kind, read.name))
                elif state == "on":
                    size = len(skill_line(read.name, read.info.description))
                    full[kind] = full[kind] or len(skills) >= MAX_SKILLS_ON or line_chars + size > SKILL_LINES_CHARS
                    if not full[kind]:
                        line_chars += size
                        skill = self._skill(read)
                        skills[skill.key] = skill
                    else:
                        state = "off"
                        capped.append((kind, read.name))
                rows[kind].append(self._row(read, record, state))
        if capped:
            cleared = self._copy_records()
            for kind, name in capped:
                cleared[kind][name]["on"] = None
            try:
                self._write_state(cleared)
                self._records = cleared
            except OSError as e:
                log.warning("could not clear the switch-on of items past a cap in %s: %s", STATE_FILE, e)

        snapshot = self._snapshot_of(tools, skills)
        waiting = sum(1 for kind in KINDS for r in rows[kind] if r["state"] in ("draft", "changed", "found"))
        compare = (rows["tools"], rows["skills"], waiting, skipped, ignored, self._notice)
        if compare == self._compare and snapshot == self._snapshot:
            return False
        first = self._compare is None
        self._compare = compare
        if snapshot != self._snapshot:
            self._snapshot = snapshot
        if not first:
            self.version += 1
        self._view = self._build_view(rows["tools"], rows["skills"], skipped, ignored, waiting)
        return not first

    def _all_stems(self, kind: str) -> set[str]:
        suffix = SUFFIX[kind]
        try:
            return {n[: -len(suffix)] for n in os.listdir(self._folder(kind)) if n.endswith(suffix)}
        except OSError:
            return set()

    def _own_tool(self, read: _Read) -> OwnTool:
        info = read.info
        return OwnTool(read.name, info.decl, tuple(info.params), info.changes_things, info.text, read.sha256,
                       self._folder("tools") / (read.name + ".py"))

    def _skill(self, read: _Read) -> Skill:
        info = read.info
        return Skill(read.name, skill_key(read.name), info.description, info.body, read.sha256)

    @staticmethod
    def _snapshot_of(tools: dict[str, OwnTool], skills: dict[str, Skill]) -> Snapshot:
        if not tools and not skills:
            return EMPTY
        by_name = sorted(tools)
        offered = ((USE_SKILL,) if skills else ()) + tuple(tools[n].decl for n in by_name)
        lines = tuple(sorted((s.name, s.description) for s in skills.values()))
        live = frozenset({("tools", t.name, t.sha256) for t in tools.values()}
                         | {("skills", s.name, s.sha256) for s in skills.values()})
        return Snapshot(MappingProxyType({n: tools[n] for n in by_name}),
                        MappingProxyType(dict(sorted(skills.items()))), offered, lines, live)

    def _row(self, read: _Read, record: dict | None, state: str) -> dict:
        info = read.info
        broken = state == "broken"
        origin = record.get("origin") if record else "found"
        asked = record.get("asked") if record else None
        if read.kind == "tools":
            params = list(info.params) if info is not None and not broken else []
            return {
                "name": read.name,
                "called": OWN_PREFIX + read.name,
                "state": state,
                "origin": origin,
                "description": None if broken else info.description,
                "parameters": [{"name": p.name, "type": p.type, "description": p.description,
                                "required": p.required, "enum": list(p.enum) if p.enum is not None else None}
                               for p in params],
                "changes_things": bool(info.changes_things) if info is not None and not broken else False,
                "problems": list(read.problems),
                "warnings": list(read.warnings),
                "sha256": read.sha256,
                "modified": read.modified,
                "asked": asked,
            }
        return {
            "name": read.name,
            "state": state,
            "origin": origin,
            "description": None if broken else info.description,
            "chars": len(info.body) if info is not None and not broken and info.body else 0,
            "problems": list(read.problems),
            "warnings": list(read.warnings),
            "sha256": read.sha256,
            "modified": read.modified,
            "asked": asked,
        }

    def _build_view(self, tools: list, skills: list, skipped: dict, ignored: list, waiting: int = 0) -> dict:
        return {
            "version": self.version,
            "tools": tools,
            "skills": skills,
            "waiting": waiting,
            "skipped": dict(skipped),
            "ignored": list(ignored),
            "folders": {"tools": os.path.realpath(self.root / "tools"),
                        "skills": os.path.realpath(self.root / "skills"),
                        "removed": os.path.realpath(self.root / REMOVED)},
            "notice": self._notice,
            "feature_off": None,
            "templates": {"tool": TOOL_TEMPLATE, "skill": SKILL_TEMPLATE},
            "limits": dict(LIMITS),
        }

    def _live_state(self, read: _Read, record: dict | None) -> str:
        state = self._state_of(read, record)
        if state == "on" and (read.kind, read.name, read.sha256) not in self._snapshot.live:
            return "off"  # its hash matches but it is past a cap
        return state

    def _item_of(self, read: _Read) -> dict:
        record = self._records[read.kind].get(read.name)
        state = self._live_state(read, record)
        out = self._row(read, record, state)
        out["kind"] = read.kind
        info = read.info
        if info is not None and info.text is not None:
            out["text"] = info.text
            out["readonly"] = False
        else:  # it can't be shown as it is: marks for what decode refuses, or nothing when it is over the cap
            data = read.data
            out["text"] = files.display_text(data) if data is not None and len(data) <= FILE_BYTES else ""
            out["readonly"] = True
        if state == "broken" or info is None:
            out["sees"] = None
        elif read.kind == "tools":
            out["sees"] = json.dumps(info.decl, ensure_ascii=False)
        else:
            out["sees"] = skill_line(read.name, info.description)[1:]
        return out


_NO_TURN = SimpleNamespace(addons=None, asked="", stop=None, local=False, seconds_left=45.0, loaded_skills=None)
"""What `call` reads for turn=None: the fields of an empty TurnExtras (section 9.7)."""


def _arg(args: dict, key: str) -> str:
    value = args.get(key)
    return "" if value is None else str(value)


def _outcome_kind(result, called: str) -> str:
    """A word for the log line; never the arguments or the result."""
    if result.ok:
        return "value"
    text = str(result.text)
    kinds = (
        (f"The {called} tool failed: ", "failed"),
        (f"The {called} tool needs the Python module ", "missing module"),
        (f"The {called} tool asked for typed input", "input"),
        (f"The {called} tool took longer than ", "time limit"),
        (f"The {called} tool printed more than 1 MB", "output limit"),
        (f"The {called} tool stopped without an answer", "no answer"),
        (f"The {called} tool couldn't be started: ", "not started"),
        (f"The {called} tool wasn't run: ", "no job object"),
        (f"Python took too long to start for the {called} tool", "no ready line"),
    )
    if text == "Stopped by the user.":
        return "stopped"
    for start, kind in kinds:
        if text.startswith(start):
            return kind
    return "said"


def _far_refusal(phrase: str) -> str:
    has = "has" if phrase.startswith("line ") else "have"
    return f"Nothing was saved: {phrase} {has} text far to the right, where the user may not see it."


def _fix_these(tool: str, problems) -> str:
    return f"Nothing was saved. Fix these and call {tool} again: " + "; ".join(problems)[:1000]


def _whole(text: str) -> str:
    """`text` with each lone surrogate (half of an emoji) as "?", so it can be written as UTF-8."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _real_root(data_dir: Path) -> Path:
    """The folder the files really live in. A packaged Python (the Microsoft Store one) redirects %LOCALAPPDATA%: the
    data folder itself can resolve to the plain path while everything inside it resolves into the package's own
    storage, so the root is taken from a child that is a real folder (tools, then skills). A child that is a symlink or
    a junction is never used, so a linked folder can't move the root, addons.json or addons_removed to its target;
    with neither, the data folder's own real path."""
    for kind in KINDS:
        child = data_dir / kind
        try:
            usable = child.is_dir() and not child.is_symlink() and not child.is_junction()
        except OSError:
            usable = False
        if usable:
            return Path(os.path.realpath(child)).parent
    return Path(os.path.realpath(data_dir))


def _discard(path: Path, *, root: Path) -> None:
    """The only deleting code in jarvis.addons: a file directly in `root`/addons_removed, or a `.`-named `.tmp` file in
    `root`/tools, `root`/skills or `root` itself. Any other path raises ValueError."""
    path = Path(os.path.realpath(path))
    root = Path(os.path.realpath(root))
    parent = path.parent
    removed = parent == root / REMOVED
    tmp = (path.name.startswith(".") and path.name.endswith(".tmp") and len(path.name) > len(".tmp") + 1
           and parent in (root, root / "tools", root / "skills"))
    if not (removed or tmp):
        raise ValueError(f"Jarvis does not delete {path}.")
    path.unlink(missing_ok=True)
