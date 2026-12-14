"""The offline index of SolidWorks' API help: pages shaped like the real decompiled ones (2026 SP2.1)."""
import sqlite3
import subprocess

import pytest

from jarvis.cad import api_help
from jarvis.cad.api_help import Entry, build, extract, format_entries, search
from jarvis.cad.geometry import CadError

RIB = """\ufeff<html><head><title>InsertRib Method (IFeatureManager)</title>
<xml><MSHelp:Keyword Index="F" Term="SolidWorks.Interop.sldworks.IFeatureManager.InsertRib" /></xml></head>
<body><form><input name="x"></form>
<div id="Thickness_box" class="dxpopupbubble"><DL><DT><I>Thickness</I></DT><DD>Rib thickness</DD></DL></div>
<div id="mainbody">
 <div class="saveHistory"></div>
             Inserts a rib.
<h1 class="heading"><span>.NET Syntax</span></h1><div id="syntaxSection">
<DIV class=LanguageSpecific id=Syntax_VB><table><tr><td><pre>Sub InsertRib( _
&nbsp;&nbsp;&nbsp;ByVal <i><a class="parameter">Is2Sided</a></i> As System.Boolean _
) </pre></td></tr></table></div>
<DIV class=LanguageSpecific id=Syntax_CS><table><tr><td><pre>void InsertRib(
&nbsp;&nbsp;&nbsp;System.bool <i><a class="parameter" id="Is2Sided">Is2Sided</a></i>,
&nbsp;&nbsp;&nbsp;System.double <i><a class="parameter" id="Thickness">Thickness</a></i>
)</pre></td></tr></table></div>
<h4 class=dxh4>Parameters</h4><DL><DT><I>Is2Sided</I></DT>
<DD><P>True if the rib is double-sided,
 false if single sided</P></DD><DT><I>Thickness</I></DT>
<DD>Rib thickness</DD></DL>
<h4 class=dxh4>Return Value</h4><A href="x.html">IFeature</A></div>
<h1 class="heading"><span>Remarks</span></h1><div id="remarksSection" class="section">
<P class=apiRemarksText>Select the sketch first.</P><UL><LI><P>1 = profile&nbsp;selections</P></UL></div>
<a name="seealsobookmark"></a><h1 class="heading"><span>See Also</span></h1><div id="seealsoSection">x</div>
</div></body></html>"""

ENDS = """<html><head><title>swEndConditions_e Enumeration </title>
<xml><MSHelp:Keyword Index="F" Term="SolidWorks.Interop.swconst.swEndConditions_e" /></xml></head><body>
<div id="mainbody"> End conditions for creation of a variety of features.
<h1 class="heading"><span>Syntax</span></h1><div id="syntaxSection">
<DIV class=LanguageSpecific id=Syntax_CS><table><tr><td><pre>public enum swEndConditions_e : System.Enum</pre></td></tr></table></div></div>
<h1 class="heading"><span>Members</span></h1><div id="enummembersSection"><TABLE CLASS="FilteredItemListTable">
<TR VALIGN="top"><TH>Member</TH><TH>Description</TH></TR>
<TR><TD CLASS=MemberNameCell><strong>swEndCondBlind</strong></TD><TD CLASS="DescriptionCell">0</TD></TR>
<TR><TD CLASS=MemberNameCell><strong>swEndCondThroughAll</strong></TD><TD CLASS="DescriptionCell">1</TD></TR>
<TR><TD CLASS=MemberNameCell><strong>swEndCondUpToVertex</strong></TD><TD CLASS="DescriptionCell">3 =&nbsp;Do not use</TD></TR>
</TABLE></div></div></body></html>"""

THREAD = """<html><head><title>IThreadFeatureData Interface</title>
<xml><MSHelp:Keyword Index="F" Term="SolidWorks.Interop.sldworks.IThreadFeatureData" /></xml></head><body>
<div id="mainbody"> Allows access to a thread feature.
<h1 class="heading"><span>.NET Syntax</span></h1><div id="syntaxSection">
<DIV class=LanguageSpecific id=Syntax_CS><table><tr><td><pre>public interface IThreadFeatureData </pre></td></tr></table></div></div>
</div></body></html>"""

NAMESPACE = "<html><head><title>SolidWorks.Interop.sldworks Namespace</title></head><body>" \
            "<div id=\"mainbody\">Lists.</div></body></html>"


def test_extract_reads_a_method_page():
    e = extract(RIB)
    assert e.name == "IFeatureManager.InsertRib"
    assert e.title == "InsertRib Method (IFeatureManager)"
    assert e.summary == "Inserts a rib."
    assert e.signature == "void InsertRib(System.bool Is2Sided, System.double Thickness)"
    assert e.params == "Is2Sided: True if the rib is double-sided, false if single sided\nThickness: Rib thickness"
    assert e.returns == "IFeature"
    assert e.remarks == "Select the sketch first. 1 = profile selections"
    assert e.enums == ""


def test_extract_reads_an_enum_page():
    e = extract(ENDS)
    assert e.name == "swEndConditions_e"
    assert e.summary == "End conditions for creation of a variety of features."
    assert e.enums == "swEndCondBlind = 0, swEndCondThroughAll = 1, swEndCondUpToVertex = 3 (Do not use)"
    assert e.params == "" and e.remarks == ""


def test_extract_skips_pages_without_a_syntax_block():
    assert extract(NAMESPACE) is None
    assert extract("") is None


def fake_decompile(pages):
    def decompile(chm, out):
        out.mkdir(parents=True, exist_ok=True)
        for name, html in pages.items():
            (out / name).write_text(html, encoding="utf-8")
        (out / "dotnet2005.css").write_text("x", encoding="utf-8")
    return decompile


def test_build_and_search_with_a_fake_decompile(tmp_path):
    chm = tmp_path / "help.chm"
    chm.write_bytes(b"x")
    db = tmp_path / "data" / "help.db"
    n = build([chm], db, fake_decompile({"a.html": RIB, "b.html": ENDS, "c.htm": THREAD, "d.html": NAMESPACE}),
              tmp_path / "scratch")
    assert n == 3 and db.exists()
    assert [e.name for e in search(db, "rib")] == ["IFeatureManager.InsertRib"]
    assert search(db, "thread feature data")[0].name == "IThreadFeatureData"
    assert search(db, "end conditions")[0].name == "swEndConditions_e"
    assert search(db, "swEndCondThroughAll")[0].name == "swEndConditions_e"
    assert search(db, "insert rib")[0].name == "IFeatureManager.InsertRib"
    assert search(db, "zebra") == []
    assert search(db, "") == []
    assert search(db, 'rib" OR (') == search(db, "rib")  # FTS syntax in a question can't break the query


def test_build_replaces_the_old_index_in_one_go(tmp_path):
    chm = tmp_path / "help.chm"
    chm.write_bytes(b"x")
    db = tmp_path / "help.db"
    build([chm], db, fake_decompile({"a.html": RIB}), tmp_path / "s1")
    assert build([chm], db, fake_decompile({"b.html": ENDS}), tmp_path / "s2") == 1
    assert search(db, "rib") == [] and search(db, "end conditions")
    assert not list(tmp_path.glob("help.db.*"))  # no temporary file left


def test_a_build_that_finds_no_pages_fails_and_keeps_the_old_index(tmp_path):
    # final review I5: hh.exe can silently write nothing; an empty index would then be kept for good
    chm = tmp_path / "help.chm"
    chm.write_bytes(b"x")
    db = tmp_path / "help.db"
    build([chm], db, fake_decompile({"a.html": RIB}), tmp_path / "s1")
    with pytest.raises(CadError, match="no pages"):
        build([chm], db, fake_decompile({}), tmp_path / "s2")
    assert search(db, "rib") and not list(tmp_path.glob("help.db.*"))


def test_search_puts_a_name_match_first(tmp_path):
    other = RIB.replace("IFeatureManager.InsertRib", "IModelDoc2.InsertRib2").replace(
        "InsertRib Method (IFeatureManager)", "InsertRib2 Method (IModelDoc2)").replace(
        "Inserts a rib.", "Inserts a rib; obsolete, rib rib rib.")
    chm = tmp_path / "help.chm"
    chm.write_bytes(b"x")
    db = tmp_path / "help.db"
    build([chm], db, fake_decompile({"a.html": other, "b.html": RIB}), tmp_path / "s")
    assert search(db, "InsertRib")[0].name == "IFeatureManager.InsertRib"
    assert len(search(db, "rib", limit=1)) == 1


def test_search_puts_a_current_call_before_an_obsolete_one_of_the_exact_name(tmp_path):
    # live 2026-12-10: "hole wizard" gave IModelDoc.HoleWizard and IModelDoc2.HoleWizard, both obsolete, first
    old = RIB.replace("IFeatureManager.InsertRib", "IModelDoc2.HoleWizard").replace(
        "InsertRib Method (IFeatureManager)", "HoleWizard Method (IModelDoc2)").replace(
        "Inserts a rib.", "Obsolete. Superseded by IFeatureManager::HoleWizard5.")
    new = RIB.replace("IFeatureManager.InsertRib", "IFeatureManager.HoleWizard5").replace(
        "InsertRib Method (IFeatureManager)", "HoleWizard5 Method (IFeatureManager)").replace(
        "Inserts a rib.", "Creates a Hole Wizard hole.")
    chm = tmp_path / "help.chm"
    chm.write_bytes(b"x")
    db = tmp_path / "help.db"
    build([chm], db, fake_decompile({"a.html": old, "b.html": new}), tmp_path / "s")
    assert [e.name for e in search(db, "hole wizard")] == ["IFeatureManager.HoleWizard5", "IModelDoc2.HoleWizard"]


def test_search_weighs_every_name_match_not_only_the_best_hundred_by_text(tmp_path):
    # live 2026-12-10: 139 entries have hole wizard in their names; HoleWizard5 wasn't among bm25's first 120
    decoy = ENDS.replace("swEndConditions_e", "swHoleWizardThing{i}_e").replace(
        "End conditions for creation of a variety of features.", "Hole wizard hole wizard hole wizard values.")
    target = RIB.replace("IFeatureManager.InsertRib", "IFeatureManager.HoleWizard5").replace(
        "InsertRib Method (IFeatureManager)", "HoleWizard5 Method (IFeatureManager)").replace(
        "Inserts a rib.", "Creates customized holes of various kinds.")
    pages = {f"d{i}.html": decoy.replace("{i}", str(i)) for i in range(150)}
    pages["t.html"] = target
    chm = tmp_path / "help.chm"
    chm.write_bytes(b"x")
    db = tmp_path / "help.db"
    build([chm], db, fake_decompile(pages), tmp_path / "s")
    assert search(db, "hole wizard")[0].name == "IFeatureManager.HoleWizard5"


def test_parameters_without_a_description_are_left_out():
    bare = RIB.replace("<DD>Rib thickness</DD>", "<DD> </DD>")
    assert extract(bare).params.splitlines() == [
        "Is2Sided: True if the rib is double-sided, false if single sided"]


def test_search_on_a_missing_index_is_empty(tmp_path):
    assert search(tmp_path / "nothing.db", "rib") == []


def test_format_entries_cuts_at_the_limit():
    e = extract(RIB)
    text = format_entries([e])
    assert text.startswith("IFeatureManager.InsertRib: Inserts a rib.\nvoid InsertRib(")
    assert "Is2Sided: True if" in text and "Returns: IFeature" in text and "Remarks: Select the sketch" in text
    long = format_entries([e] * 20, max_chars=1500)
    assert len(long) <= 1500 and long.endswith("…")
    assert format_entries([]) == ""
    enum = format_entries([extract(ENDS)])
    assert "Values: swEndCondBlind = 0" in enum


def test_hh_decompile_copies_the_chm_to_a_path_without_spaces(tmp_path, monkeypatch):
    """Live 2026-12-09: hh.exe -decompile wrote nothing for C:\\Program Files\\...\\sldworksapi.chm."""
    src = tmp_path / "with space" / "help.chm"
    src.parent.mkdir()
    src.write_bytes(b"chm")
    seen = {}

    def run(args, **kw):
        seen["args"], seen["kw"] = args, kw
        return subprocess.CompletedProcess(args, 0)
    monkeypatch.setattr(api_help.subprocess, "run", run)
    out = tmp_path / "out"
    api_help.hh_decompile(src, out)
    exe, flag, target, copy = seen["args"]
    assert exe.lower().endswith("hh.exe") and flag == "-decompile" and target == str(out)
    assert " " not in copy and copy.endswith(".chm")
    assert seen["kw"]["timeout"] == 600 and seen["kw"]["check"] is False
