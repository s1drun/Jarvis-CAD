from jarvis.config import Config
from jarvis.projects import BAD_NAME, NO_NAME, Projects
from jarvis.tools.projects import ProjectTools
from jarvis.tools.registry import ToolContext, dispatch


def tools(tmp_path):
    ticks = iter(range(1_765_450_000, 1_765_460_000))  # one second per write: two opens never tie on "used"
    return ProjectTools(Projects(tmp_path, clock=lambda: float(next(ticks))))


def test_open_says_whether_it_was_made_or_opened(tmp_path):
    t = tools(tmp_path)
    assert t.open("boat") == "Made a new project called boat, sir."
    t.close()
    assert t.open("Boat") == "Opened the project boat, sir."
    assert t.open("boat") == "The project boat is already open, sir."


def test_opening_another_says_the_first_was_closed(tmp_path):
    t = tools(tmp_path)
    t.open("boat")
    assert t.open("gearbox") == "Closed the project boat. Made a new project called gearbox, sir."


def test_close_and_list(tmp_path):
    t = tools(tmp_path)
    assert t.close() == "No project is open, sir."
    assert t.listing() == "You have no projects yet, sir. Say open project and a name to start one."
    t.open("boat")
    t.open("gearbox")
    assert t.listing() == "You have 2 projects, sir, most recent first: gearbox and boat. gearbox is open."
    assert t.close() == "Closed the project gearbox, sir; back to the general chat."
    assert t.listing() == "You have 2 projects, sir, most recent first: gearbox and boat."


def test_bad_names_and_no_projects_are_said_as_they_are(tmp_path):
    ctx = ToolContext(spotify=None, config=Config(), project_tools=tools(tmp_path))
    assert dispatch("project", {"action": "open", "name": "a/b"}, ctx) == BAD_NAME
    assert dispatch("project", {"action": "open"}, ctx) == NO_NAME
    assert dispatch("project", {"action": "list"}, ToolContext(spotify=None, config=Config())) == \
        "Projects aren't available right now."


def test_one_project_and_three_are_worded(tmp_path):
    t = tools(tmp_path)
    t.open("alpha")
    assert t.listing() == "You have one project, sir, most recent first: alpha. alpha is open."
    t.open("beta")
    t.open("gamma")
    assert "3 projects" in t.listing() and "gamma, beta and alpha" in t.listing()


def test_an_unknown_action_is_a_sentence(tmp_path):
    ctx = ToolContext(spotify=None, config=Config(), project_tools=tools(tmp_path))
    assert dispatch("project", {"action": "delete"}, ctx) == "I can open, close or list projects, sir."


# --- project_picture ----------------------------------------------------------------------------------------------

from datetime import datetime  # noqa: E402


def _jpeg(colour=(200, 30, 30)):
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(buf, "JPEG")
    return buf.getvalue()


def picture_tools(tmp_path):
    store = Projects(tmp_path, clock=lambda: datetime(2026, 12, 11, 14, 2).timestamp())
    return ProjectTools(store), store


def test_project_picture_lists_and_shows(tmp_path):
    import base64
    t, store = picture_tools(tmp_path)
    t.open("boat")
    one, two = _jpeg(), _jpeg((0, 0, 255))
    store.add_picture("boat", one, "what hull is this")
    store.add_picture("boat", two, "")
    assert t.run("project_picture", {}) == t.run("project_picture", {"number": None}) == (
        "The project boat has 2 pictures, sir: 1, sent Friday 11 December at 14:02, about what hull is this; "
        "2, sent Friday 11 December at 14:02.")
    shown = t.run("project_picture", {"number": 1})
    assert shown == [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                  "data": base64.b64encode(one).decode()}},
                     {"type": "text", "text": "Picture 1 of the project boat, sent Friday 11 December at 14:02, "
                                              "about what hull is this."}]
    assert t.run("project_picture", {"number": 2})[1]["text"] == \
        "Picture 2 of the project boat, sent Friday 11 December at 14:02."


def test_project_picture_sentences(tmp_path):
    import pytest
    t, store = picture_tools(tmp_path)
    with pytest.raises(ValueError, match="^No project is open, sir.$"):
        t.run("project_picture", {})
    t.open("boat")
    for args in ({}, {"number": 1}):
        with pytest.raises(ValueError, match="^The project boat has no pictures yet, sir.$"):
            t.run("project_picture", args)
    store.add_picture("boat", _jpeg(), "")
    store.add_picture("boat", _jpeg(), "")
    for number in (0, 3, -1, "two", True, 1.5):
        with pytest.raises(ValueError) as err:
            t.run("project_picture", {"number": number})
        assert str(err.value) == "The project boat has 2 pictures, sir: pick 1 to 2."
    ctx = ToolContext(spotify=None, config=Config(), project_tools=t)
    assert dispatch("project_picture", {"number": 9}, ctx) == "The project boat has 2 pictures, sir: pick 1 to 2."
    assert dispatch("project_picture", {"number": 2}, ctx)[0]["type"] == "image"


def test_project_picture_with_one_picture_says_one(tmp_path):
    t, store = picture_tools(tmp_path)
    t.open("boat")
    store.add_picture("boat", _jpeg(), "the deck?")
    assert t.run("project_picture", {}) == \
        "The project boat has one picture, sir: 1, sent Friday 11 December at 14:02, about the deck."
    ctx = ToolContext(spotify=None, config=Config(), project_tools=t)
    assert dispatch("project_picture", {"number": 4}, ctx) == "The project boat has one picture, sir: pick 1."


def test_a_damaged_or_missing_picture_file_is_a_sentence(tmp_path):
    t, store = picture_tools(tmp_path)
    t.open("boat")
    store.add_picture("boat", _jpeg(), "")
    store.add_picture("boat", b"not a picture at all", "")
    store.add_picture("boat", b"", "")
    (store.folder("boat") / "pictures" / "001.jpg").unlink()
    ctx = ToolContext(spotify=None, config=Config(), project_tools=t)
    for n in (1, 2, 3):
        said = dispatch("project_picture", {"number": n}, ctx)
        assert said == f"Picture {n} of the project boat can't be read, sir.", said
        assert str(tmp_path) not in said and "Traceback" not in said


def test_project_picture_is_offered_with_nothing_required():
    from jarvis.tools.registry import TOOLS
    tool = next(t for t in TOOLS if t["name"] == "project_picture")
    assert tool["input_schema"]["required"] == [] and not tool.get("strict", False)
    assert tool["input_schema"]["properties"]["number"]["type"] == "integer"


def test_a_damaged_project_file_is_opened_not_made(tmp_path):
    t = tools(tmp_path)
    t.open("boat")
    t.close()
    (t.store.folder("boat") / "project.json").write_text("{not json", encoding="utf-8")
    assert t.listing() == "You have one project, sir, most recent first: boat."
    assert t.open("boat") == "Opened the project boat, sir."
