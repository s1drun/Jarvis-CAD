"""cad_lookup: SolidWorks' API help, offline, and the index built in the background at start."""
import os
import time

from test_cad_api_help import RIB, THREAD, fake_decompile

from jarvis.tools.cad import Cad
from jarvis.tools.cad_lookup import CadLookup, HelpIndex


def chm(tmp_path, name="sldworksapi.chm"):
    f = tmp_path / "help" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x")
    return f


def test_lookup_before_the_index_exists_says_so(tmp_path):
    look = CadLookup(tmp_path / "help.db", ready=lambda: False, installed=lambda: True)
    assert look.run({"query": "rib"}) == "I'm still reading SolidWorks' help, sir; ask again in a minute."


def test_lookup_without_solidworks_help_says_so(tmp_path):
    look = CadLookup(tmp_path / "help.db", ready=lambda: False, installed=lambda: False)
    assert look.run({"query": "rib"}) == "SolidWorks' API help isn't installed on this PC, sir."


def test_lookup_finds_entries_and_says_when_there_are_none(tmp_path):
    index = HelpIndex(tmp_path / "help.db", [chm(tmp_path)], fake_decompile({"a.html": RIB, "b.html": THREAD}),
                      tmp_path / "scratch")
    index.start().join(10)
    look = CadLookup(index.db, ready=index.ready, installed=index.installed)
    said = look.run({"query": "rib"})
    assert "InsertRib" in said and "Thickness" in said and len(said) <= 1500
    assert look.run({"query": "zebra"}) == "SolidWorks' API help has nothing on zebra, sir."
    assert look.run({"query": " "}) == "What should I look up, sir? A command or a few words, like rib or hole wizard."


def test_the_index_is_built_in_the_background_only_when_missing_or_older_than_the_help(tmp_path):
    made = []
    pages = fake_decompile({"a.html": RIB})

    def decompile(c, out):
        made.append(c.name)
        pages(c, out)
    help_file = chm(tmp_path)
    index = HelpIndex(tmp_path / "data" / "help.db", [help_file], decompile, tmp_path / "scratch")
    assert not index.ready() and index.installed()
    index.start().join(10)
    assert index.ready() and made == ["sldworksapi.chm"]
    assert not (tmp_path / "scratch").exists()  # the unpacked pages are cleared away
    assert HelpIndex(index.db, [help_file], decompile, tmp_path / "scratch").start() is None  # up to date
    later = time.time() + 60
    os.utime(help_file, (later, later))  # SolidWorks was updated
    HelpIndex(index.db, [help_file], decompile, tmp_path / "scratch").start().join(10)
    assert made == ["sldworksapi.chm", "sldworksapi.chm"]


def test_a_build_that_fails_is_logged_and_lookup_says_so(tmp_path):
    def broken(c, out):
        raise OSError("hh.exe is missing")
    index = HelpIndex(tmp_path / "help.db", [chm(tmp_path)], broken, tmp_path / "scratch")
    index.start().join(10)
    look = CadLookup(index.db, ready=index.ready, installed=index.installed, failed=index.failed)
    assert look.run({"query": "rib"}) == "I couldn't read SolidWorks' API help, sir; the log says why."


def test_missing_help_files_mean_not_installed(tmp_path):
    index = HelpIndex(tmp_path / "help.db", [tmp_path / "nope.chm"], fake_decompile({}), tmp_path / "scratch")
    assert index.start() is None and not index.installed()


def test_cad_routes_cad_lookup_without_solidworks(tmp_path):
    def no_solidworks():
        raise AssertionError("cad_lookup needs no SolidWorks")
    look = CadLookup(tmp_path / "help.db", ready=lambda: False, installed=lambda: True)
    c = Cad(connect=no_solidworks, lookup=look)
    assert c.run("cad_lookup", {"query": "rib"}).startswith("I'm still reading")
    assert Cad(connect=no_solidworks).run("cad_lookup", {"query": "rib"}) == (
        "SolidWorks' API help isn't set up, sir.")
