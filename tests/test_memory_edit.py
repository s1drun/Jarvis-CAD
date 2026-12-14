"""Memory.edit and the sentence constants (spec PART 1, sections 7.1 and 10.5)."""

import pytest

from jarvis import memory as mem
from jarvis.memory import MAX_CHARS, MAX_ITEMS, Fact, Memory


def make(tmp_path, clock=lambda: 1000.0):
    return Memory(tmp_path / "memory.json", clock=clock)


def test_the_sentences_are_todays_exact_ones():
    assert mem.EMPTY == "What should I remember? Ask the user."
    assert mem.TOO_LONG == "That's too long to remember: put it in one short sentence."
    assert mem.SECRET == "I don't keep passwords, PINs or codes: a memory file isn't the place for them."
    assert mem.FULL == f"I can remember {MAX_ITEMS} things at most: forget some first."
    assert mem.DUPLICATE == "I already remember that."


def test_add_still_uses_those_sentences(tmp_path):
    m = make(tmp_path)
    for text, said in [("  ", mem.EMPTY), ("x" * (MAX_CHARS + 1), mem.TOO_LONG),
                       ("my password is hunter2", mem.SECRET)]:
        with pytest.raises(ValueError) as e:
            m.add(text)
        assert str(e.value) == said
    for i in range(MAX_ITEMS):
        m.add(f"fact number {i}")
    with pytest.raises(ValueError) as e:
        m.add("one more")
    assert str(e.value) == mem.FULL


def test_edit_keeps_the_id_the_created_date_and_the_place(tmp_path):
    times = iter([10.0, 20.0, 30.0])
    m = make(tmp_path, clock=lambda: next(times))
    a, b, c = m.add("alpha"), m.add("bravo"), m.add("charlie")
    new = m.edit(b.id, "  bravo   two. ")
    assert new == Fact(b.id, "bravo two", 20.0)
    assert [f.text for f in m.items()] == ["charlie", "bravo two", "alpha"]
    assert Memory(tmp_path / "memory.json").items()[1] == new  # saved


def test_edit_raises_forgotten_and_version_and_tells_listeners(tmp_path):
    m = make(tmp_path)
    fact = m.add("alpha")
    told = []
    m.add_listener(lambda: told.append(1))
    forgotten, version = m.forgotten, m.version
    m.edit(fact.id, "beta")
    assert (m.forgotten, m.version) == (forgotten + 1, version + 1)
    assert told == [1]


def test_edit_to_identical_text_changes_nothing(tmp_path):
    m = make(tmp_path)
    fact = m.add("alpha")
    told = []
    m.add_listener(lambda: told.append(1))
    forgotten, version = m.forgotten, m.version
    assert m.edit(fact.id, "alpha") is fact
    assert m.edit(fact.id, "  alpha. ") is fact
    assert told == [] and (m.forgotten, m.version) == (forgotten, version)


def test_edit_that_only_changes_the_case_is_a_change(tmp_path):
    m = make(tmp_path)
    fact = m.add("alpha")
    assert m.edit(fact.id, "Alpha").text == "Alpha"


def test_edit_to_another_facts_text_is_a_duplicate(tmp_path):
    m = make(tmp_path)
    a, b = m.add("alpha"), m.add("bravo")
    told = []
    m.add_listener(lambda: told.append(1))
    with pytest.raises(ValueError) as e:
        m.edit(b.id, "ALPHA")
    assert str(e.value) == mem.DUPLICATE
    assert told == [] and m.items()[0] == b


def test_edit_of_an_unknown_id_is_none(tmp_path):
    m = make(tmp_path)
    m.add("alpha")
    assert m.edit("nope", "beta") is None


def test_edit_refuses_with_the_same_checks_as_add(tmp_path):
    m = make(tmp_path)
    fact = m.add("alpha")
    for text, said in [("", mem.EMPTY), (" . ", mem.EMPTY), ("x" * (MAX_CHARS + 1), mem.TOO_LONG),
                       ("the pin code is 4521", mem.SECRET)]:
        with pytest.raises(ValueError) as e:
            m.edit(fact.id, text)
        assert str(e.value) == said
    assert m.items() == [fact]


def test_a_secret_is_refused_even_for_an_unknown_id(tmp_path):
    m = make(tmp_path)
    with pytest.raises(ValueError):
        m.edit("nope", "my password is hunter2")
