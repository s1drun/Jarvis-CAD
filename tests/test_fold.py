from jarvis.fold import fit_record, fold_input
from jarvis.memory import is_secret


def test_fit_record_drops_secret_lines():
    text = "What it is:\n- a boat\nDecided:\n- the shed code is 4521\n- oak keel"
    assert fit_record(text) == "What it is:\n- a boat\nDecided:\n- oak keel"


def test_fit_record_drops_whole_oldest_lines_of_the_fullest_section():
    text = "What it is:\n- a boat\nDecided:\n" + "\n".join(f"- decision {i:02d} " + "x" * 30 for i in range(10))
    out = fit_record(text, limit=200)
    assert len(out) <= 200 and out.startswith("What it is:\n- a boat\nDecided:\n")
    assert "decision 09" in out and "decision 00" not in out
    assert all(line in text.splitlines() for line in out.splitlines())  # nothing cut mid-line


def test_fit_record_strips_and_keeps_a_short_record():
    assert fit_record("  What it is:\n- a boat\n\n") == "What it is:\n- a boat"


def test_fold_input_lists_the_record_then_the_exchanges():
    got = fold_input("", [{"user": "hull 1.2 m", "jarvis": "Noted, sir."}])
    assert got == ("The record so far:\n(empty: the project is new)\n\nOlder exchanges to fold in, oldest first:\n"
                   "User: hull 1.2 m\nJarvis: Noted, sir.")


def test_is_secret_is_public():
    assert is_secret("my password is hunter2") and not is_secret("the hull is 1.2 m")


# --- the record keeps every measurement: only plain credentials are dropped ---------------------------------------
import pytest  # noqa: E402

from jarvis.fold import is_credential  # noqa: E402

MEASUREMENT_LINES = [
    "- hinge pin 6 mm, 100 mm long",
    "- 4 dowel pins 8 mm, 120 mm apart",
    "- Frames at 100 200 300 400 500 600 mm",
    "- Gear combination 20 and 60 teeth, 120 mm centres",
    "- bevel at 45 degrees, draft 3°",
    "- bore 22 mm ±0.05 mm, H7 fit",
    "- bolts M8x1.25, 30 mm long, 8 of them",
    "- outer box 3200 1100 400 mm",
    "- the pin is 6 mm and the code name is gearbox 2000",
    "- part number 4521-889-120, 12 pins of 3 mm",
]

CREDENTIAL_LINES = [
    "- the Wi-Fi password is hunter2",
    "- API key: sk-ant-REDACTEDREDACTEDREDACTED",
    "- the alarm code is 4521",
    "- the shed PIN is 4521",
]


@pytest.mark.parametrize("line", MEASUREMENT_LINES)
def test_a_measurement_line_is_never_dropped(line):
    text = "Measurements:\n" + line
    assert fit_record(text) == text
    assert not is_credential(line)


@pytest.mark.parametrize("line", CREDENTIAL_LINES)
def test_a_plain_credential_line_is_dropped(line):
    assert fit_record("Decided:\n- oak keel\n" + line) == "Decided:\n- oak keel"
    assert is_credential(line)


def test_the_remember_rule_is_unchanged_and_still_strict():
    # memory.is_secret keeps refusing these for `remember`; only the record uses the narrower rule
    assert is_secret("- 4 dowel pins 8 mm, 120 mm apart") and is_secret("- Frames at 100 200 300 400 500 600 mm")


# --- the chat summary ---------------------------------------------------------------------------------------------
def test_fit_summary_drops_credentials_and_oldest_lines_to_the_limit():
    from jarvis.fold import fit_summary
    text = "- the wifi password is hunter2\n" + "".join(f"- line {n}\n" for n in range(1000))
    out = fit_summary(text, limit=200)
    assert "hunter2" not in out and len(out) <= 200 and out.endswith("- line 999")
    assert all(line.startswith("- line ") for line in out.splitlines())  # whole lines only


def test_fit_summary_of_nothing_usable_is_empty():
    from jarvis.fold import fit_summary
    assert fit_summary("   \n") == "" and fit_summary("- " + "x" * 300, limit=100) == ""


def test_summary_input_lists_the_summary_then_the_exchanges():
    from jarvis.fold import summary_input
    got = summary_input("", [{"user": "hull 1.2 m", "jarvis": "Noted, sir."}])
    assert got == ("The summary so far:\n(empty: this is the start of the chat)\n\n"
                   "Next older exchanges to add, oldest first:\nUser: hull 1.2 m\nJarvis: Noted, sir.")
    assert summary_input("- a boat", []).startswith("The summary so far:\n- a boat")
