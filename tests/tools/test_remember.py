import pytest

from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.tools.registry import ToolContext, dispatch


@pytest.fixture
def ctx(tmp_path):
    return ToolContext(spotify=None, config=Config(), memory=Memory(tmp_path / "memory.json"))


def run(ctx, name, **args):
    return dispatch(name, args, ctx)


def texts(ctx):
    return [f.text for f in ctx.memory.items()]


def test_remember(ctx):
    assert run(ctx, "remember", fact="my sister is called Liis") == "I'll remember that"
    assert run(ctx, "remember", fact="My sister is called Liis.") == "I already remember that"
    assert texts(ctx) == ["my sister is called Liis"]


def test_remember_explains_what_it_wont_keep(ctx):
    assert run(ctx, "remember", fact="my password is hunter2").startswith("I don't keep passwords, PINs or codes")
    assert dispatch("remember", {}, ctx) == "What should I remember? Ask the user."
    assert texts(ctx) == []


def test_forget(ctx):
    assert run(ctx, "forget", which="my sister") == "There's nothing in my memory"
    run(ctx, "remember", fact="my sister is called Liis")
    run(ctx, "remember", fact="my brother is called Mart")
    run(ctx, "remember", fact="I take my coffee black")
    run(ctx, "remember", fact="Mart's birthday is in June")
    assert run(ctx, "forget", which="my car") == "I don't remember anything like that"
    assert run(ctx, "forget", which="called") == "I don't remember anything like that"  # says nothing about which
    assert run(ctx, "forget", which="Mart") == \
        "Which one: 'Mart's birthday is in June', or 'my brother is called Mart'?"
    assert run(ctx, "forget", which="my sister's name") == "Forgotten: my sister is called Liis"
    assert texts(ctx) == ["Mart's birthday is in June", "I take my coffee black", "my brother is called Mart"]


@pytest.mark.parametrize("which", ["all", "everything", "all of it", "every thing you remember",
                                   "everything about me", "everything you know about me", "all about it"])
def test_forgetting_everything_is_for_the_page(ctx, which):
    run(ctx, "remember", fact="my sister is called Liis")
    assert run(ctx, "forget", which=which) == \
        "To forget everything, use Forget everything under Memory in the page's settings"
    assert texts(ctx) == ["my sister is called Liis"]


@pytest.mark.parametrize("which", ["everything about my sister", "all about my sister",
                                   "everything you know about my sister",
                                   "every thing you remember about my sister"])
def test_everything_about_one_thing_is_not_everything(ctx, which):
    run(ctx, "remember", fact="my name is Alex")
    run(ctx, "remember", fact="my sister is called Liis")
    assert run(ctx, "forget", which=which) == "Forgotten: my sister is called Liis"
    assert texts(ctx) == ["my name is Alex"]


def test_everything_about_one_thing_still_forgets_one_memory_at_most(ctx):
    run(ctx, "remember", fact="my sister is called Liis")
    run(ctx, "remember", fact="my sister lives in Tartu")
    assert run(ctx, "forget", which="everything about my car") == "I don't remember anything like that"
    assert run(ctx, "forget", which="everything about my sister") == \
        "Which one: 'my sister is called Liis', or 'my sister lives in Tartu'?"
    assert len(texts(ctx)) == 2


def test_forget_my_name(ctx):
    run(ctx, "remember", fact="my name is Alex")
    run(ctx, "remember", fact="my sister's name is Liis")
    assert run(ctx, "forget", which="my name") == "Forgotten: my name is Alex"
    assert texts(ctx) == ["my sister's name is Liis"]


def test_words_that_name_nothing_need_the_memory_to_say_them_outright(ctx):
    run(ctx, "remember", fact="My name is Alex")
    run(ctx, "remember", fact="my name day is on the 3rd of April")
    run(ctx, "remember", fact="the thing about Mart is that he is always late")
    for which in ("name", "that", "it", "your name", "my thing", "what I told you"):
        assert run(ctx, "forget", which=which) == "I don't remember anything like that"
    assert run(ctx, "forget", which="my name") == \
        "Which one: 'My name is Alex', or 'my name day is on the 3rd of April'?"
    assert len(texts(ctx)) == 3
    assert run(ctx, "forget", which="everything about my name day") == "Forgotten: my name day is on the 3rd of April"


def test_list_memories(ctx):
    assert run(ctx, "list_memories") == \
        "I don't remember anything about you yet. Say 'remember that' and tell me something"
    run(ctx, "remember", fact="my sister is called Liis")
    assert run(ctx, "list_memories") == "I remember one thing: my sister is called Liis"
    for n in range(6):
        run(ctx, "remember", fact=f"fact number {n}")
    assert run(ctx, "list_memories") == (
        "I remember 7 things. The latest: fact number 5; fact number 4; fact number 3; fact number 2; and "
        "fact number 1. The rest are under Memory in the page's settings")


def test_odd_arguments_from_a_small_model(ctx):
    assert dispatch("remember", {"fact": "my dog is Muki", "importance": "high"}, ctx) == "I'll remember that"
    assert dispatch("forget", {}, ctx) == "I don't remember anything like that"
    assert dispatch("list_memories", {"which": "all"}, ctx).startswith("I remember one thing")


def test_without_a_store():
    plain = ToolContext(spotify=None, config=Config())
    assert dispatch("remember", {"fact": "x"}, plain) == "Memory isn't available right now."
