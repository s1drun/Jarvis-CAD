"""The voice notes tool tells whoever listens (the page) when it wrote a note (spec PART 1, 6.3)."""

from jarvis.tools.notes import Notes


def make(tmp_path, events):
    n = Notes(folder=lambda: tmp_path, open_file=lambda path: events.append(("open", path.name)))
    n.on_change = lambda: events.append(("changed",))
    return n


def test_there_is_no_listener_at_first(tmp_path):
    assert Notes(folder=lambda: tmp_path, open_file=lambda p: None).on_change is None


def test_new_calls_on_change_once_after_writing_and_before_opening(tmp_path):
    events = []
    n = make(tmp_path, events)
    seen = []
    n.on_change = lambda: (seen.append((tmp_path / "A.txt").read_text(encoding="utf-8")), events.append(("changed",)))
    n.run({"action": "new", "title": "A", "text": "x"})
    assert events == [("changed",), ("open", "A.txt")]
    assert seen == ["x\n"]


def test_add_calls_on_change_once_after_writing_and_before_opening(tmp_path):
    (tmp_path / "A.txt").write_text("x\n", encoding="utf-8")
    events = []
    n = make(tmp_path, events)
    n.run({"action": "add", "title": "A", "text": "y"})
    assert events == [("changed",), ("open", "A.txt")]


def test_read_and_a_refused_order_do_not_call_on_change(tmp_path):
    (tmp_path / "A.txt").write_text("x\n", encoding="utf-8")
    (tmp_path / "U.txt").write_bytes("hi".encode("utf-16"))
    events = []
    n = make(tmp_path, events)
    n.run({"action": "read", "title": "A"})
    for order in ({"action": "add", "title": "U", "text": "y"}, {"action": "new", "title": "B", "text": ""}):
        try:
            n.run(order)
        except ValueError:
            pass
    assert events == []


def test_a_raising_on_change_does_not_break_the_order(tmp_path):
    events = []
    n = make(tmp_path, events)

    def boom():
        raise RuntimeError("listener broke")
    n.on_change = boom
    said = n.run({"action": "new", "title": "A", "text": "x"})
    assert said.startswith("Made the note A")
    assert events == [("open", "A.txt")]
    assert (tmp_path / "A.txt").exists()
