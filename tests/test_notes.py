import pytest

from jarvis.tools.notes import Notes


def notes(tmp_path):
    opened = []
    return Notes(folder=lambda: tmp_path, open_file=opened.append), opened


def test_new_note_is_written_on_the_desktop_and_opened(tmp_path):
    n, opened = notes(tmp_path)
    said = n.run({"action": "new", "title": "Shopping", "text": "milk and eggs"})
    assert said == "Made the note Shopping on the desktop and opened it in Notepad."
    assert (tmp_path / "Shopping.txt").read_text(encoding="utf-8") == "milk and eggs\n"
    assert opened == [tmp_path / "Shopping.txt"]


def test_a_second_note_with_the_same_title_gets_a_number(tmp_path):
    n, _ = notes(tmp_path)
    n.run({"action": "new", "title": "Shopping", "text": "a"})
    n.run({"action": "new", "title": "Shopping", "text": "b"})
    assert (tmp_path / "Shopping.txt").read_text(encoding="utf-8") == "a\n"
    assert (tmp_path / "Shopping (2).txt").read_text(encoding="utf-8") == "b\n"


def test_add_appends_to_the_last_note_or_a_named_one(tmp_path):
    (tmp_path / "shopping.txt").write_text("bread\n", encoding="utf-8")  # the user's own file
    n, opened = notes(tmp_path)
    assert n.run({"action": "add", "title": "Shopping", "text": "butter"}) == "Added it to shopping."
    assert (tmp_path / "shopping.txt").read_text(encoding="utf-8") == "bread\nbutter\n"
    n.run({"action": "new", "title": "Ideas", "text": "gear clock"})
    n.run({"action": "add", "text": "bigger gears"})
    assert (tmp_path / "Ideas.txt").read_text(encoding="utf-8") == "gear clock\nbigger gears\n"
    assert opened[-1] == tmp_path / "Ideas.txt"


def test_add_to_a_file_without_a_final_newline_starts_a_new_line(tmp_path):
    (tmp_path / "todo.txt").write_text("call mum", encoding="utf-8")
    n, _ = notes(tmp_path)
    n.run({"action": "add", "title": "todo", "text": "buy milk"})
    assert (tmp_path / "todo.txt").read_text(encoding="utf-8") == "call mum\nbuy milk\n"


def test_add_and_read_say_what_is_missing(tmp_path):
    n, _ = notes(tmp_path)
    with pytest.raises(ValueError, match="Which note, sir"):
        n.run({"action": "add", "text": "x"})
    with pytest.raises(ValueError, match="no note called Plans"):
        n.run({"action": "read", "title": "Plans"})
    with pytest.raises(ValueError, match="What should the note say"):
        n.run({"action": "new", "title": "Empty", "text": " "})
    with pytest.raises(ValueError, match="new, add or read"):
        n.run({"action": "delete", "title": "x"})


def test_read_says_the_text_and_cuts_a_long_note(tmp_path):
    n, _ = notes(tmp_path)
    n.run({"action": "new", "title": "Short", "text": "hello there"})
    assert n.run({"action": "read", "title": "short"}) == "hello there"
    n.run({"action": "new", "title": "Long", "text": "x" * 1600})
    said = n.run({"action": "read", "title": "long"})
    assert said.startswith("x" * 1500) and said.endswith(" … and 100 more characters.")


def test_unsafe_titles_become_safe_file_names(tmp_path):
    n, _ = notes(tmp_path)
    n.run({"action": "new", "title": '../a:b*c?"<d>|', "text": "t"})
    n.run({"action": "new", "title": "...", "text": "t"})
    n.run({"action": "new", "text": "no title"})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Note (2).txt", "Note.txt", "abcd.txt"]


def test_add_never_spoils_a_note_that_is_not_utf8(tmp_path):
    (tmp_path / "wide.txt").write_text("hello", encoding="utf-16")
    (tmp_path / "old.txt").write_bytes("café".encode("cp1252"))
    n, _ = notes(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    for title in ("wide", "old"):
        with pytest.raises(ValueError, match="can't add to"):
            n.run({"action": "add", "title": title, "text": "more"})
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    assert n.run({"action": "read", "title": "wide"}) == "hello"


def test_notes_follow_the_folder_and_say_where(tmp_path):
    where = {"folder": tmp_path / "desk", "place": "on the desktop"}
    where["folder"].mkdir()
    n = Notes(folder=lambda: where["folder"], open_file=lambda p: None, place=lambda: where["place"])
    assert n.run({"action": "new", "title": "hull", "text": "1.2 m"}) == \
        "Made the note hull on the desktop and opened it in Notepad."
    where.update(folder=tmp_path / "boat", place="in the project boat"); where["folder"].mkdir()
    assert n.run({"action": "new", "title": "keel", "text": "oak"}) == \
        "Made the note keel in the project boat and opened it in Notepad."
    with pytest.raises(ValueError, match="There's no note called hull in the project boat, sir."):
        n.run({"action": "read", "title": "hull"})


def test_the_last_note_is_only_the_last_one_in_this_folder(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"; a.mkdir(); b.mkdir()
    folder = [a]
    n = Notes(folder=lambda: folder[0], open_file=lambda p: None)
    n.run({"action": "new", "title": "x", "text": "1"})
    folder[0] = b
    with pytest.raises(ValueError, match="Which note, sir\\? I haven't made one yet."):
        n.run({"action": "read"})


def _make(tmp_path, *names, body="x\n"):
    for name in names:
        (tmp_path / f"{name}.txt").write_text(body, encoding="utf-8")


def test_a_spoken_title_with_filler_words_finds_the_note(tmp_path):
    _make(tmp_path, "modelboat", body="hull plans\n")
    n, _ = notes(tmp_path)
    assert n.run({"action": "read", "title": "the model boat"}) == "hull plans"
    assert n.run({"action": "read", "title": "the document called the model boat"}) == "hull plans"


def test_punctuation_case_and_spaces_do_not_matter(tmp_path):
    _make(tmp_path, "model boat", body="hull plans\n")
    n, _ = notes(tmp_path)
    assert n.run({"action": "read", "title": "Model-Boat"}) == "hull plans"
    assert n.run({"action": "read", "title": "MODELBOAT."}) == "hull plans"


def test_accents_do_not_matter(tmp_path):
    _make(tmp_path, "Café plans", body="espresso\n")
    n, _ = notes(tmp_path)
    assert n.run({"action": "read", "title": "cafe plans"}) == "espresso"
    assert n.run({"action": "read", "title": "Cafe-plans"}) == "espresso"


def test_one_clear_close_match_is_taken(tmp_path):
    _make(tmp_path, "modelboat", "garden", body="hull plans\n")
    n, _ = notes(tmp_path)
    assert n.run({"action": "read", "title": "model boats"}) == "hull plans"


def test_two_equally_close_notes_are_named_not_guessed(tmp_path):
    _make(tmp_path, "model boat 1", "model boat 2")
    n, _ = notes(tmp_path)
    with pytest.raises(ValueError, match="model boat 1.*model boat 2"):
        n.run({"action": "add", "title": "model boat", "text": "keel"})
    assert (tmp_path / "model boat 1.txt").read_text(encoding="utf-8") == "x\n"
    assert (tmp_path / "model boat 2.txt").read_text(encoding="utf-8") == "x\n"


def test_a_title_of_only_filler_words_matches_nothing(tmp_path):
    _make(tmp_path, "modelboat", "the")  # a note that is itself all filler must not match either
    n, _ = notes(tmp_path)
    with pytest.raises(ValueError, match="no note called the note"):
        n.run({"action": "read", "title": "the note"})
    with pytest.raises(ValueError, match="no note called my"):
        n.run({"action": "read", "title": "my"})


@pytest.mark.parametrize("said, kept", [
    ("shopping", "shipping list"), ("shopping", "shipping"), ("boat", "coat"),
    ("model boat", "model plane"), ("plans", "plants")])
def test_near_miss_names_never_match_and_add_never_writes_into_them(tmp_path, said, kept):
    _make(tmp_path, kept)
    n, _ = notes(tmp_path)
    with pytest.raises(ValueError, match=f"no note called {said}"):
        n.run({"action": "read", "title": said})
    with pytest.raises(ValueError, match=f"no note called {said}"):
        n.run({"action": "add", "title": said, "text": "oops"})
    assert (tmp_path / f"{kept}.txt").read_text(encoding="utf-8") == "x\n"


def test_new_keeps_the_exact_name_and_numbers_only_an_exact_clash(tmp_path):
    _make(tmp_path, "modelboat")
    n, _ = notes(tmp_path)
    assert n.run({"action": "new", "title": "the model boat", "text": "a"}).startswith(
        "Made the note the model boat ")
    assert (tmp_path / "the model boat.txt").read_text(encoding="utf-8") == "a\n"
    assert (tmp_path / "modelboat.txt").read_text(encoding="utf-8") == "x\n"
    n.run({"action": "new", "title": "modelboat", "text": "b"})
    assert (tmp_path / "modelboat (2).txt").read_text(encoding="utf-8") == "b\n"


def test_an_exact_name_still_wins_over_a_looser_one(tmp_path):
    _make(tmp_path, "model boat", "modelboat", body="x\n")
    (tmp_path / "model boat.txt").write_text("spaced\n", encoding="utf-8")
    n, _ = notes(tmp_path)
    assert n.run({"action": "read", "title": "model boat"}) == "spaced"


def test_loose_matching_works_in_a_project_notes_folder_too(tmp_path):
    folder = tmp_path / "boat"
    folder.mkdir()
    _make(folder, "hullplans", body="ribs\n")
    n = Notes(folder=lambda: folder, open_file=lambda p: None, place=lambda: "in the project boat")
    assert n.run({"action": "read", "title": "my hull plans"}) == "ribs"
    with pytest.raises(ValueError, match="no note called keel in the project boat"):
        n.run({"action": "read", "title": "keel"})


@pytest.mark.parametrize("said, kept", [
    ("model boat part 2", "model boat part 3"), ("shopping list 2", "shopping list 3"),
    ("chapter 11 notes", "chapter 12 notes"), ("gearbox design v1", "gearbox design v2"),
    ("meeting 2026-12-11", "meeting 2026-12-12"), ("project alpha 10", "project alpha 1"),
    ("gearbox v1.2", "gearbox v12"), ("model boat part two", "model boat part 3"),
    ("model boat part 3", "model boat part two"),
    # near misses that differ in one small token of a long name
    ("big gearbox design plan a", "big gearbox design plan b"),
    ("meeting notes with john left", "meeting notes with john right"),
    ("project report for june", "project report for july"),
    ("the old gearbox design", "the new gearbox design"),
    ("my big model boat hull plans", "my big model coat hull plans"),
    ("garden shed roof plan left", "garden shed roof plan lefts end")])
def test_numbers_and_small_tokens_never_cross_notes(tmp_path, said, kept):
    _make(tmp_path, kept)
    n, _ = notes(tmp_path)
    for action in ("read", "add"):
        with pytest.raises(ValueError, match="no note called|Which note"):
            n.run({"action": action, "title": said, "text": "oops"})
    assert (tmp_path / f"{kept}.txt").read_text(encoding="utf-8") == "x\n"


def test_a_correct_number_still_matches_loosely(tmp_path):
    _make(tmp_path, "model boat part 2", "model boat 2", "gearbox v1.2", body="ok\n")
    n, _ = notes(tmp_path)
    assert n.run({"action": "read", "title": "the model boat part 2"}) == "ok"
    assert n.run({"action": "read", "title": "Model-Boat 2"}) == "ok"
    assert n.run({"action": "read", "title": "Gearbox V1.2"}) == "ok"
