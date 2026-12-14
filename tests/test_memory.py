import json

import pytest

from jarvis.memory import MAX_ITEMS, Memory


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        self.t += 1  # every fact gets its own time
        return self.t


def store(tmp_path, clock=None):
    return Memory(tmp_path / "memory.json", clock=clock or Clock())


def test_remembers_across_a_restart(tmp_path):
    m = store(tmp_path)
    m.add("my sister is called Liis")
    m.add("I take my coffee black")
    again = store(tmp_path)
    assert [f.text for f in again.items()] == ["I take my coffee black", "my sister is called Liis"]  # newest first


def test_text_is_tidied(tmp_path):
    m = store(tmp_path)
    assert m.add("  my  dog is called   Muki.  ").text == "my dog is called Muki"


@pytest.mark.parametrize("text, words", [
    ("", "What should I remember"),
    ("   .", "What should I remember"),
    ("x" * 201, "too long"),
])
def test_bad_text_explains_itself(tmp_path, text, words):
    with pytest.raises(ValueError, match=words):
        store(tmp_path).add(text)


@pytest.mark.parametrize("text", [
    "my password is hunter2", "the PIN for my card is 1234", "the wifi passcode is banana", "my card's CVV is 123",
    "my bank security code is 5521", "the passphrase is correct horse",
])
def test_secrets_are_not_kept(tmp_path, text):
    m = store(tmp_path)
    with pytest.raises(ValueError, match="passwords, PINs or codes"):
        m.add(text)
    assert m.items() == []


@pytest.mark.parametrize("text", ["my cat is called Pinja", "I like pine trees", "my postcode is 50090",
                                  "I collect enamel pins"])
def test_ordinary_words_are_not_secrets(tmp_path, text):
    assert store(tmp_path).add(text).text == text


def test_the_same_thing_twice_is_kept_once(tmp_path):
    m = store(tmp_path)
    first = m.add("My sister is called Liis.")
    assert m.add("my sister is called liis") == first
    assert len(m.items()) == 1


def test_full(tmp_path):
    m = store(tmp_path)
    for n in range(MAX_ITEMS):
        m.add(f"fact number {n}")
    with pytest.raises(ValueError, match="forget some"):
        m.add("one too many")


def test_forget_and_clear(tmp_path):
    m = store(tmp_path)
    sister, coffee = m.add("my sister is called Liis"), m.add("I take my coffee black")
    v = m.forgotten
    assert m.forget(sister.id) == sister and m.forget(sister.id) is None
    assert m.forgotten == v + 1  # the brain starts a new conversation, so it is really gone
    assert m.clear() == 1 and m.items() == [] and m.forgotten == v + 2
    assert m.clear() == 0 and m.forgotten == v + 2
    assert store(tmp_path).items() == []
    assert coffee  # (kept for readability)


def test_find_by_words(tmp_path):
    m = store(tmp_path)
    m.add("my sister is called Liis")
    m.add("my brother is called Mart")
    m.add("I take my coffee black")
    assert [f.text for f in m.find("my sister's name")] == ["my sister is called Liis"]
    assert [f.text for f in m.find("the coffee thing")] == ["I take my coffee black"]
    m.add("Liis's birthday is the 5th of May")
    assert {f.text for f in m.find("Liis")} == {"my sister is called Liis", "Liis's birthday is the 5th of May"}
    assert m.find("my car") == [] and m.find("") == [] and m.find("called") == []


def test_prompt_lines_are_the_newest_that_fit_in_the_order_they_were_said(tmp_path):
    m = store(tmp_path)
    for text in ("a" * 50, "b" * 50, "c" * 50):
        m.add(text)
    def texts(lines):
        return [line.split("] ", 1)[1] for line in lines]
    assert texts(m.prompt_lines(max_chars=1000)) == ["a" * 50, "b" * 50, "c" * 50]
    assert texts(m.prompt_lines(max_chars=140)) == ["b" * 50, "c" * 50]  # the date counts too


def test_listeners_hear_every_change(tmp_path):
    m = store(tmp_path)
    told = []
    m.add_listener(lambda: told.append(len(m.items())))
    fact = m.add("my sister is called Liis")
    m.forget(fact.id)
    m.add("I take my coffee black")
    m.clear()
    assert told == [1, 0, 1, 0]


@pytest.mark.parametrize("content", ["not json {", '{"items": "nope"}', "[]", "",
                                     '{"items": [{"id": 1}, {"id": "a", "text": "ok", "created": 5}]}'])
def test_damaged_file_keeps_what_it_can(tmp_path, content):
    (tmp_path / "memory.json").write_text(content, encoding="utf-8")
    assert [f.text for f in store(tmp_path).items()] in ([], ["ok"])


def test_saved_as_json(tmp_path):
    store(tmp_path).add("my sister is called Liis")
    data = json.loads((tmp_path / "memory.json").read_text(encoding="utf-8"))
    assert [i["text"] for i in data["items"]] == ["my sister is called Liis"]


def test_an_unwritable_folder_keeps_it_in_memory(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    m = Memory(blocker / "memory.json")  # its folder is a file: saving fails
    assert m.add("my sister is called Liis").text == "my sister is called Liis"
    assert [f.text for f in m.items()] == ["my sister is called Liis"]


# --- review fixes -------------------------------------------------------------------------------
from datetime import datetime  # noqa: E402


@pytest.mark.parametrize("text", [
    "the alarm code is 4521", "the door code is 1234", "the garage code is 9 9 1 2", "the gate code: 0042",
    "my card number is 4111 1111 1111 1111", "the safe combination is 12 34 56", "the wifi key is hunter22",
    "my social security number is 123-45-6789", "my bank pin is 1234",
])
def test_codes_people_say_aloud_are_not_kept(tmp_path, text):
    m = store(tmp_path)
    with pytest.raises(ValueError, match="passwords, PINs or codes"):
        m.add(text)
    assert m.items() == []


@pytest.mark.parametrize("text", ["I use a password manager called Bitwarden", "I'm a ten-pin bowling fan",
                                  "my favourite band is Pin Drop", "my zip code is 50090", "my area code is 555",
                                  "my phone number is 5551234"])
def test_ordinary_things_near_secret_words_are_kept(tmp_path, text):
    assert store(tmp_path).add(text).text == text


@pytest.mark.parametrize("which", ["that I like sushi", "that I don't like olives",
                                   "the thing about my dog in the garden", "my sister's dog"])
def test_one_shared_common_word_is_not_a_match(tmp_path, which):
    m = store(tmp_path)
    for text in ("I like jazz", "I don't drink coffee", "my brother lives in Tartu", "my sister is called Liis"):
        m.add(text)
    assert m.find(which) == []


def test_most_of_what_was_said_is_a_match(tmp_path):
    m = store(tmp_path)
    m.add("I have a dentist appointment tomorrow at 10")
    m.add("my sister is called Liis")
    assert [f.text for f in m.find("the dentist appointment on Friday")] == [
        "I have a dentist appointment tomorrow at 10"]
    assert [f.text for f in m.find("what I said about my sister")] == ["my sister is called Liis"]


def test_prompt_lines_carry_the_day_they_were_said(tmp_path):
    m = Memory(tmp_path / "memory.json", clock=lambda: datetime(2026, 12, 4, 20, 0).timestamp())
    m.add("I have a dentist appointment tomorrow at 10")
    assert m.prompt_lines(1000) == ["[4 Dec 2026] I have a dentist appointment tomorrow at 10"]


def test_version_goes_up_with_every_change(tmp_path):
    m = store(tmp_path)
    v = m.version
    fact = m.add("I like jazz")
    m.add("I like jazz")  # already known: no change
    m.forget(fact.id)
    m.forget(fact.id)  # already gone: no change
    m.add("I like tea")
    m.clear()
    assert m.version == v + 4


def test_a_file_with_a_byte_order_mark_loads(tmp_path):
    (tmp_path / "memory.json").write_text(json.dumps({"items": [{"id": "a", "text": "I like jazz", "created": 5}]}),
                                          encoding="utf-8-sig")  # PowerShell 5.1 and old Notepad write this
    assert [f.text for f in store(tmp_path).items()] == ["I like jazz"]


def test_a_file_that_wont_read_is_put_aside_not_overwritten(tmp_path):
    broken = '{"items": [{"id": "a", "text": "I like jazz", "created": 5},]}'  # one stray comma
    (tmp_path / "memory.json").write_text(broken, encoding="utf-8")
    m = store(tmp_path)
    m.add("my sister is called Liis")
    assert (tmp_path / "memory.json.bad").read_text(encoding="utf-8") == broken
    assert [f.text for f in store(tmp_path).items()] == ["my sister is called Liis"]


@pytest.mark.parametrize("encoding", ["cp1257", "utf-16"])  # an ANSI save, and PowerShell 5.1's ">"
def test_a_file_that_is_not_utf8_is_put_aside_too(tmp_path, encoding):
    saved = json.dumps({"items": [{"id": "a", "text": "my brother Jüri lives in Pärnu", "created": 5}]},
                       ensure_ascii=False).encode(encoding)
    (tmp_path / "memory.json").write_bytes(saved)
    m = store(tmp_path)
    assert m.items() == []
    assert (tmp_path / "memory.json.bad").read_bytes() == saved
    m.add("my sister is called Liis")
    assert [f.text for f in store(tmp_path).items()] == ["my sister is called Liis"]


@pytest.mark.parametrize("created", [1764835200000, -1764835200000, 1e300])  # milliseconds from a hand edit, ...
def test_a_memory_whose_date_is_no_date_is_still_known(tmp_path, created):
    dated = datetime(2026, 12, 4, 20, 0).timestamp()
    (tmp_path / "memory.json").write_text(json.dumps({"items": [
        {"id": "a", "text": "I like jazz", "created": created},
        {"id": "b", "text": "I take my coffee black", "created": dated}]}), encoding="utf-8")
    m = store(tmp_path)
    assert set(m.prompt_lines(4000)) == {"I like jazz", "[4 Dec 2026] I take my coffee black"}  # the one undated
    assert {f.text for f in m.items()} == {"I like jazz", "I take my coffee black"}


def test_a_date_too_big_to_be_a_number_is_a_bad_memory_not_a_crash(tmp_path):
    (tmp_path / "memory.json").write_text(
        '{"items": [{"id": "a", "text": "I like jazz", "created": 1' + "0" * 400 + "},"
        ' {"id": "b", "text": "I take my coffee black", "created": 5}]}', encoding="utf-8")
    assert [f.text for f in store(tmp_path).items()] == ["I take my coffee black"]


def test_a_save_is_on_the_disk_before_it_replaces_the_file(tmp_path, monkeypatch):
    import os
    calls, fsync, replace = [], os.fsync, os.replace

    def synced(fd):
        calls.append(("fsync", os.fstat(fd).st_size))  # the size by then: everything was flushed first
        fsync(fd)

    def replaced(src, dst):
        calls.append(("replace", os.path.basename(dst)))
        replace(src, dst)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", replaced)
    store(tmp_path).add("my sister is called Liis")
    assert calls == [("fsync", (tmp_path / "memory.json").stat().st_size), ("replace", "memory.json")]
    assert [f.text for f in store(tmp_path).items()] == ["my sister is called Liis"]


def test_the_cap_is_300_and_replace_keeps_the_rules(tmp_path):
    assert MAX_ITEMS == 300
    m = Memory(tmp_path / "m.json")
    a, b = m.add("I like jazz"), m.add("I like tea")
    with pytest.raises(ValueError):
        m.replace(a.id, "i like tea")  # another memory already says that
    with pytest.raises(ValueError):
        m.replace(a.id, "x" * 201)
    new, old = m.replace(a.id, "I like blues")
    assert (new.source, old.source, m.version) == ("auto", "", 3)
    assert m.edit(a.id, "I like folk").source == ""  # the user's own wording is not "auto"
