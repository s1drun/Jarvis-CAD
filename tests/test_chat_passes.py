import threading
from unittest.mock import MagicMock

from fakes import FakeClient, Turn
from jarvis.brain import Brain
from jarvis.chat_passes import RETRY_S, Passes
from jarvis.chats import Chats, from_page
from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.tools.registry import ToolContext


def stores(tmp_path, clock=None):
    clk = clock or (lambda: 1_800_000_000.0)
    store = Projects(tmp_path, clock=clk)
    chats = Chats(tmp_path, clock=clk, projects=store)
    chats.follow_projects(store)
    return store, chats


def setup_passes(tmp_path, *turns, clock=None, mode="api", local=None):
    clk = clock or (lambda: 1_800_000_000.0)
    store, chats = stores(tmp_path, clk)
    client = FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode=mode)
    ctx = ToolContext(spotify=MagicMock(), config=config, projects=store, chats=chats)
    brain = Brain(client, config, ctx, clock=clk, local_client=local, spawn=lambda job: job())
    passes = Passes(brain, chats, projects=store, clock=clk)
    chats.add_listener(passes.on_switch)
    return passes, chats, store, client


def sub_chat_with(chats, store, project, n):
    store.open(project)
    chat_id = chats.current().id
    for i in range(n):
        chats.before_user(f"q{i}")
        chats.add_exchange(chat_id, f"q{i}", f"a{i}")
    return chat_id


def test_opening_a_project_continues_its_latest_sub_chat(tmp_path):
    store, chats = stores(tmp_path)
    store.open("boat")
    first = chats.current().id
    chats.before_user("hull?")
    chats.add_exchange(first, "hull?", "1.2 m.")
    with from_page():
        store.close()
        store.open("boat")
    assert chats.current().id == first and chats.current().project == "boat"


def test_opening_a_project_with_no_sub_chat_starts_one_in_it(tmp_path):
    store, chats = stores(tmp_path)
    store.open("boat")
    assert chats.current().project == "boat" and not chats.current().saved
    store.close()
    assert chats.current().project is None


def test_a_new_sub_chat_starts_from_the_record_not_older_messages(tmp_path):
    store, chats = stores(tmp_path)
    store.open("boat")
    (store.folder("boat") / "record.txt").write_text("What it is:\n- oak", encoding="utf-8")
    old = chats.current().id
    chats.before_user("old question")
    chats.add_exchange(old, "old question", "old answer")
    chats.start_new("boat")
    client = FakeClient(Turn(["Fine."]))
    config = Config(home_city="Tallinn", brain_mode="api")
    brain = Brain(client, config, ToolContext(spotify=MagicMock(), config=config, projects=store, chats=chats),
                  clock=lambda: 0.0, spawn=lambda job: job())
    chats.before_user("new question")
    list(brain.respond("new question"))
    request = client.requests[0]
    assert [m["content"] for m in request["messages"]] == ["new question"]
    assert "- oak" in str(request["system"])


def test_leaving_a_sub_chat_folds_it_into_the_record_and_marks_it(tmp_path):
    passes, chats, store, client = setup_passes(tmp_path, Turn(["What it is:\n- a boat\nDecided:\n- oak"]))
    i = sub_chat_with(chats, store, "boat", 3)
    chats.start_new(None)  # left
    assert passes.run_pending() == 1
    assert store.record("boat").startswith("What it is:") and chats.meta(i)["record_done_upto"] == 3
    assert len(chats.exchanges(i)) == 3


def test_a_general_chat_has_no_record_fold(tmp_path):
    passes, chats, store, client = setup_passes(tmp_path)
    first = chats.current().id
    chats.before_user("hi")
    chats.add_exchange(first, "hi", "Hello.")
    chats.start_new(None)
    assert passes.run_pending() == 0 and client.requests == []


def test_three_quiet_minutes_trigger_a_pass_once(tmp_path):
    now = [0.0]
    passes, chats, store, _ = setup_passes(tmp_path, Turn(["What it is:\n- x"]), clock=lambda: now[0])
    sub_chat_with(chats, store, "boat", 1)
    now[0] = 179
    passes.tick()
    assert passes.run_pending() == 0
    now[0] = 181
    passes.tick()
    passes.tick()
    assert passes.run_pending() == 1
    passes.tick()
    assert passes.run_pending() == 0


def test_a_pass_that_gave_way_is_tried_again_and_a_failed_one_backs_off(tmp_path):
    now = [0.0]
    passes, chats, store, client = setup_passes(
        tmp_path, Turn(["What it is:\n- x"], stop_reason="max_tokens"), Turn(["What it is:\n- x"]),
        Turn(["What it is:\n- y"]), clock=lambda: now[0])
    i = sub_chat_with(chats, store, "boat", 1)
    chats.start_new(None)
    assert passes.run_pending() == 0 and chats.meta(i)["record_done_upto"] == 0  # failed: nothing marked
    now[0] = RETRY_S - 1
    passes.tick()
    assert passes.run_pending() == 0 and len(client.requests) == 1  # still backing off
    now[0] = RETRY_S + 1
    passes.tick()
    assert passes.run_pending() == 1 and chats.meta(i)["record_done_upto"] == 1

    # gave way (a turn or another background job holds the brain): no failure, tried again at the next tick
    j = sub_chat_with(chats, store, "kayak", 1)
    chats.start_new(None)
    passes.brain._fold_lock.acquire()
    assert passes.run_pending() == 0 and len(client.requests) == 2  # no call made
    passes.brain._fold_lock.release()
    assert chats.meta(j)["record_done_upto"] == 0
    passes.tick()
    assert passes.run_pending() == 1 and chats.meta(j)["record_done_upto"] == 1


def test_chats_left_unprocessed_at_close_are_done_after_the_next_start(tmp_path):
    passes, chats, store, client = setup_passes(tmp_path, Turn(["What it is:\n- a boat"]))
    i = sub_chat_with(chats, store, "boat", 2)
    store2 = Projects(tmp_path)  # a new start
    chats2 = Chats(tmp_path, projects=store2)
    brain = passes.brain
    again = Passes(brain, chats2, projects=store2)
    assert i in chats2.unprocessed()
    again.catch_up()
    assert again.run_pending() == 1 and chats2.meta(i)["record_done_upto"] == 2


def test_a_pass_for_a_deleted_project_does_nothing(tmp_path):
    import shutil
    passes, chats, store, client = setup_passes(tmp_path)
    i = sub_chat_with(chats, store, "boat", 1)
    chats.start_new(None)
    shutil.rmtree(store.folder("boat"))
    assert passes.run_pending() == 0 and client.requests == []


def test_project_listing_counts_messages_of_all_its_sub_chats(tmp_path):
    store, chats = stores(tmp_path)
    store.open("boat")
    for n in range(2):
        chats.start_new("boat")
        chats.before_user(f"q{n}")
        path = chats.history_path(chats.current().id)
        path.write_text('{"id":"a"}\n{"id":"b"}\n\n', encoding="utf-8")
    assert store.listing()["items"][0]["messages"] == 4


def test_renaming_a_project_keeps_its_open_sub_chat_open(tmp_path):
    store, chats = stores(tmp_path)
    store.open("boat")
    chats.before_user("hull?")
    chat_id = chats.current().id
    chats.add_exchange(chat_id, "hull?", "1.2 m.")
    store.rename("boat", "ship")
    chats.project_renamed("boat", "ship")
    assert chats.current().id == chat_id and chats.current().project == "ship"
    assert chats.exchanges(chat_id)[0]["user"] == "hull?"


def test_an_empty_chat_is_never_listed_and_leaves_no_folder(tmp_path):
    store, chats = stores(tmp_path)
    empty = chats.current().id
    chats.before_user("open the boat project")  # saved for the question...
    assert chats.listing()["items"] == []  # ...but nothing was said yet: not listed
    assert (chats.root / empty).is_dir()
    store.open("boat")  # the turn opened a project: the old chat is left empty
    assert not (chats.root / empty).exists()
    assert [r["id"] for r in chats.listing()["items"]] == []
    assert all(r["id"] != empty for r in chats.older()["months"] and chats.older()["months"][0]["items"] or [])


def test_a_chat_with_something_in_it_is_kept_when_left(tmp_path):
    store, chats = stores(tmp_path)
    first = chats.current().id
    chats.before_user("hi")
    chats.add_exchange(first, "hi", "Hello.")
    chats.start_new(None)
    assert (chats.root / first).is_dir() and [r["id"] for r in chats.listing()["items"]] == [first]


def test_the_worker_thread_starts_and_stops(tmp_path):
    passes, *_ = setup_passes(tmp_path)
    passes.start()
    passes.stop()
    assert all(not t.is_alive() or t.daemon for t in threading.enumerate() if t.name == "chat-passes")
