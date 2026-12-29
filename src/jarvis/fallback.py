"""Keyword commands that work without Claude (offline, or Claude unavailable)."""

from __future__ import annotations

import re
from collections.abc import Callable

from jarvis.projects import check_name

_TARGET = r"(?: (?:the )?(?:music|song|track|playback|spotify|it|this(?: song)?))?"

_PATTERNS: list[tuple[re.Pattern, str, dict]] = [
    (re.compile(rf"(?:pause|stop){_TARGET}"), "spotify_pause", {}),
    (re.compile(rf"(?:resume|unpause|continue){_TARGET}|play(?: (?:the )?music)?"), "spotify_resume", {}),
    (re.compile(rf"(?:next|skip){_TARGET}|next one"), "spotify_next", {}),
    (re.compile(rf"(?:previous|go back|back|last){_TARGET}"), "spotify_previous", {}),
    (re.compile(r"(?:turn (?:it|the volume|the music) up|turn up(?: the)? (?:volume|music)|volume up|louder)"),
     "spotify_volume", {"step": "up"}),
    (re.compile(r"(?:turn (?:it|the volume|the music) down|turn down(?: the)? (?:volume|music)|volume down|quieter)"),
     "spotify_volume", {"step": "down"}),
]

_NAME = r"j\w{0,2}v(?:is|ie|ys|es|us)\b"  # Whisper often mishears the name: Javis, Jervis, Jarvie
_PREFIX = re.compile(rf"^(?:(?:hey )?{_NAME}\s*)?(?:please\s+|can you\s+|could you\s+)?")


def _normalize(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = re.sub(r"[^\w\s']", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = _PREFIX.sub("", t)
    return re.sub(r"\s+please$", "", t).strip()


# Said in a hurry it comes repeated or with a word around it: "stop, stop", "okay, Jarvis, stop", "no, stop it now".
# Nothing else may follow, so "stop the music" stays a request.
_STOP_WORD = (r"(?:stop(?: (?:it|talking|that))?|enough|that's enough|that is enough|be quiet|quiet|shut up"
              r"|cancel(?: that)?|never ?mind|forget it)")
_STOP_FILL = rf"(?:ok|okay|alright|all right|no|wait|hey|just|please|now|{_NAME}|thanks|thank you)"
_STOP = re.compile(rf"(?:{_STOP_FILL} )*{_STOP_WORD}(?: (?:{_STOP_WORD}|{_STOP_FILL}))*")


def is_stop_phrase(text: str) -> bool:
    """'Stop', 'that's enough', 'shut up'...: the user wants Jarvis to stop talking (not the music)."""
    return bool(_STOP.fullmatch(_normalize(text)))


_END = re.compile(
    r"(?:(?:ok|okay|alright|all right|no|nope) )?"
    r"(?:thanks|thank you|cheers|that's all|that is all|that's it|that'll be all|that will be all|no|nope"
    r"|no thanks|no thank you|nothing|nothing else|i'm good|i am good|i'm fine|bye|goodbye)"
    rf"(?: (?:thanks|thank you|{_NAME}|sir|bye))*")


def is_end_phrase(text: str) -> bool:
    """'Thanks', 'that's all', 'no'...: the user is done talking (or a stop phrase)."""
    return bool(_END.fullmatch(_normalize(text))) or is_stop_phrase(text)


_YES_WORDS = r"(?:yes|yeah|yep|yup|sure|do it|go ahead|remove it|delete it|correct|that's right|absolutely|of course)"
_YES = re.compile(rf"{_YES_WORDS}(?: (?:{_YES_WORDS}|please|sir|{_NAME}|thanks|thank you))*")


def is_yes(text: str) -> bool:
    """'Yes', 'yeah, remove it', 'go ahead': a plain yes to a question Jarvis just asked; nothing more in it."""
    return bool(_YES.fullmatch(_normalize(text)))


_API = r"(?:api|a p i|claude|cloud)"  # Whisper may write "API" as "A.P.I."
_MODE_WORDS = r"(?: (?:ai|mode|model))*"  # "go local AI mode", "back to Claude mode"
_TO_LOCAL = re.compile(
    rf"go local(?:ly)?{_MODE_WORDS}|local(?: ai| model)?(?: mode)|local ai"
    r"|switch to (?:the )?local(?: mode| ai| model)?|use (?:the )?local (?:ai|model)"
    r"|(?:turn on|enable) local mode|turn (?:the )?local (?:mode|ai|model) on")
_TO_API = re.compile(
    rf"(?:go )?back to (?:the )?{_API}{_MODE_WORDS}|switch (?:back )?to (?:the )?(?:{_API}|online)"
    rf"|(?:{_API}|online) mode"
    rf"|go online|use (?:the )?{_API}|(?:turn off|disable|exit|leave) local mode"
    r"|turn (?:the )?local (?:mode|ai|model) off")


# The same inside a longer sentence ("can we change it to local AI mode now?"): a verb that moves it, then the mode
# at the very end, so "go back to the API docs" or "change the song to local radio" stay what they were.
# Only as a command: before the verb come lead-in words and one request at most ("okay, thanks for that, but can
# we ..."). A question or a remark that mentions a mode ("does this go to the cloud?") switches nothing.
# The short phrases above take the same words around them: "okay, go local", "never mind, back to Claude now".
_BRAIN_WORDS = r"(?: (?:ai|mode|model|brain))*"
_MOVE = r"\b(?:switch|change|go|move|turn|put|set|get)\b(?: [\w']+){0,3}? (?:back )?(?:to|into|in|on)"
_TAIL = rf"(?: (?:now|please|again|instead|then|thanks|thank you|{_NAME}|sir|for me|for now))*$"
_LEAD = (rf"(?:ok|okay|alright|all right|right|so|well|now|then|and|but|yes|yeah|hey|{_NAME}|sir|please|just|good"
         r"|great|fine|never ?mind|(?:thanks|thank you|cheers)(?: for that)?)")
_ASK_USE = r"(?:(?:can|could|will|would|shall) (?:you|we)|let's|let us|i(?: want|'d like| would like) you to|(?:i think )?we should)"
_ASK = rf"(?:{_ASK_USE}|i(?: want|'d like| would like) to|i wanna)"  # "I want to switch to ...": the verb is explicit
_COMMAND = rf"(?:{_LEAD} )*(?:{_ASK} (?:{_LEAD} )*)?"
_COMMAND_USE = rf"(?:{_LEAD} )*(?:{_ASK_USE} (?:{_LEAD} )*)?"
# The bare short phrases ("go online", "use Claude") take only lead-in words in front, never a request or an
# obligation: "I need to go online" and "will you use Claude" are remarks and switch nothing.
_LEADS = rf"(?:(?:{_LEAD}|let's|let us) )*"
_TO_LOCAL_IN = re.compile(
    rf"(?:{_LEADS}(?:{_TO_LOCAL.pattern})|{_COMMAND}{_MOVE} (?:the )?local{_BRAIN_WORDS}"
    rf"|{_COMMAND_USE}(?:use|turn on|enable|activate|start) (?:the )?local (?:ai|mode|model|brain){_BRAIN_WORDS}){_TAIL}")
_TO_API_IN = re.compile(
    rf"(?:{_LEADS}(?:{_TO_API.pattern})|{_COMMAND}{_MOVE} (?:the )?(?:{_API}|online){_BRAIN_WORDS}"
    rf"|{_COMMAND_USE}(?:turn off|disable|exit|leave|stop) (?:the )?local (?:ai|mode|model|brain){_BRAIN_WORDS}){_TAIL}")
_NOT = re.compile(r"\b(?:don't|do not|never(?! mind)|not)\b")  # "never mind, go local" is a lead-in, not a no


def brain_switch(text: str) -> str | None:
    """'Go local' -> "local", 'back to Claude' -> "api". Alone, or as a command in a longer sentence ('okay, can we
    switch to local mode now?'); never a question or a remark about the modes, and never when the sentence says not
    to. 'Go back' stays music."""
    t = _normalize(text)
    if _TO_LOCAL.fullmatch(t):
        return "local"
    if _TO_API.fullmatch(t):
        return "api"
    if _NOT.search(t):
        return None
    if _TO_LOCAL_IN.fullmatch(t):
        return "local"
    if _TO_API_IN.fullmatch(t):
        return "api"
    return None


_FREE = r"(?:local )?(?:un ?restricted|uncensored)"
_KIND = r"(?: (?:local|ai|mode|model|brain))*"
_KIND_SAID = r"(?: (?:local|ai|mode|model|brain))+"
# "go", "switch it to the", "put the local model in", "go back to": only the model may be named, nothing else
_ITSELF = r"(?: (?:it|yourself|(?:the |your )?(?:local )?(?:ai|mode|model|brain)))?"
_CHANGE = rf"{_COMMAND}(?:go|get|switch|change|move|put|set|turn){_ITSELF}(?: back)?(?: (?:to|into|in))?(?: (?:the|an))?"
_USE = r"(?:use|turn on|enable|activate|start)"
_QUIT = r"(?:turn off|disable|exit|leave|stop|get out of)"
_FREE_ON = re.compile(
    rf"(?:{_LEADS}{_FREE}(?:{_KIND_SAID}(?: on)?| on)|{_CHANGE} {_FREE}{_KIND}"
    rf"|{_LEADS}(?:i want|give me) (?:the )?{_FREE}{_KIND_SAID}"
    rf"|{_COMMAND_USE}{_USE} (?:the )?{_FREE}{_KIND}|{_COMMAND_USE}turn (?:the )?{_FREE}{_KIND} on){_TAIL}")
_FREE_OFF = re.compile(
    rf"(?:{_LEADS}(?:restricted{_KIND_SAID}|back to restricted{_KIND}|{_FREE}{_KIND} off)|{_CHANGE} restricted{_KIND}"
    rf"|{_COMMAND_USE}{_QUIT} (?:the )?{_FREE}{_KIND}|{_COMMAND_USE}turn (?:the )?{_FREE}{_KIND} off){_TAIL}")
_NORMAL = re.compile(
    rf"(?:{_LEADS}(?:back to (?:the )?normal{_KIND}|normal{_KIND_SAID})|{_COMMAND_USE}use the normal{_KIND_SAID}"
    rf"|{_COMMAND}(?:go|get|switch|change)(?: back)?(?: to)?(?: the)? normal{_KIND}){_TAIL}")


def restriction_switch(text: str, on: bool) -> bool | None:
    """'Go unrestricted' -> True, 'go restricted' -> False: only as a command, like brain_switch. `on`: the local
    model is answering unrestricted now; only then do 'back to normal' and 'normal mode' mean this."""
    t = _normalize(text)
    if _NOT.search(t):
        return None
    if _FREE_ON.fullmatch(t):
        return True
    if _FREE_OFF.fullmatch(t) or (on and _NORMAL.fullmatch(t)):
        return False
    return None


# --- timers ----------------------------------------------------------------------------------
_ONES = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
          "nineteen"]
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}
_WORD_NUMBERS = {"a": 1, "an": 1, **{w: i + 1 for i, w in enumerate(_ONES)}, **{w: i + 10 for i, w in enumerate(_TEENS)},
                 **_TENS}
_NUM = (rf"(?:\d+|(?:{'|'.join(_TENS)})(?: (?:{'|'.join(_ONES)}))?|{'|'.join(_TEENS)}|{'|'.join(_ONES)}|an|a)")
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)"
_PART = rf"{_NUM} (?:and a half )?{_UNIT}(?: and a half)?"
_DUR = rf"(?:half an hour|half a minute|{_PART}(?: (?:and )?{_PART})?)"
_UNIT_S = {"s": 1, "m": 60, "h": 3600}

_TIMER = re.compile(rf"(?:(?:set|start|make)(?: me)? )?(?:a |an |the )?(?:(?P<d1>{_DUR}) timer"
                    rf"|timer (?:for |of )?(?P<d2>{_DUR}))")
# Timers or reminders must be named: "stop everything" or "clear all" is for the AI (it may mean the music).
_CANCEL = re.compile(r"(?P<verb>cancel|stop|delete|remove|clear|turn off) (?P<what>(?:all |the |my )?"
                     r"(?:timers?|reminders?)(?: and (?:the |my )?(?:timers?|reminders?))?)")
_LIST = re.compile(
    r"(?:what|which) (?:timers|reminders)(?: do i have| are (?:set|running|on))?"
    r"|(?:do i have|are there) any (?:timers|reminders)(?: set| running)?"
    r"|(?:list|show)(?: me)? (?:my |the )?(?:timers|reminders)"
    r"|how (?:much time|long)(?: is)? left(?: on (?:the|my) timer)?"
    r"|(?:what's|what is) left on (?:the|my) timer|time left on (?:the|my) timer")
_SNOOZE = re.compile(rf"(?:snooze(?: it| that| the (?:timer|reminder))?(?: (?:for )?(?P<d1>{_DUR}|{_NUM}))?"
                     rf"|remind me again(?: in (?P<d2>{_DUR}))?"
                     rf"|(?:give me )?(?P<d3>{_NUM}) more minutes?)")  # a bare number is minutes


def _number(word: str) -> int:
    if word.isdigit():
        return int(word)
    return sum(_WORD_NUMBERS[w] for w in word.split())


def _minutes(duration: str | None) -> float | None:
    """'an hour and a half' -> 90, '90 seconds' -> 1.5."""
    if not duration:
        return None
    if duration == "half an hour":
        return 30
    if duration == "half a minute":
        return 0.5
    seconds = 0.0
    for m in re.finditer(rf"({_NUM}) (and a half )?({_UNIT})( and a half)?", duration):
        amount = _number(m.group(1)) + (0.5 if m.group(2) or m.group(4) else 0)
        seconds += amount * _UNIT_S[m.group(3)[0]]
    return seconds / 60


def _timer_command(t: str) -> tuple[str, dict] | None:
    m = _TIMER.fullmatch(t)
    if m:
        return "set_timer", {"minutes": _minutes(m.group("d1") or m.group("d2")), "label": None}
    m = _CANCEL.fullmatch(t)
    if m:
        what = m.group("what")
        kinds = {k for k in ("timer", "reminder") if k in what}
        if len(kinds) == 2:
            return "cancel_reminder", {"which": "all"}
        kind = kinds.pop()
        plural = what.startswith("all ") or f"{kind}s" in what
        return "cancel_reminder", {"which": f"all {kind}s" if plural else kind}
    if _LIST.fullmatch(t):
        return "list_reminders", {}
    m = _SNOOZE.fullmatch(t)
    if m:
        amount = m.group("d1") or m.group("d2") or m.group("d3")
        minutes = _number(amount) if amount and re.fullmatch(_NUM, amount) else _minutes(amount)
        return "snooze_reminder", {"minutes": minutes}
    return None


# --- memory ----------------------------------------------------------------------------------
# "Remember that ..." keeps the rest as said (original case). Not "remember that time we ..." or a question.
_REMEMBER = re.compile(rf"^[\s,.!]*(?:(?:hey |ok |okay )?{_NAME}[\s,.!]+)?(?:please[\s,]+)?remember that[\s,]+"
                       r"(?!(?:time|day|night|one|song|guy|girl|man|woman|place|movie|film|game|show|book|restaurant)"
                       r"\b)(?P<fact>[^?]+?)[\s.!]*$", re.I)
# These need the AI: "remember that, thanks" (what was "that"?), "she likes horses" (who?), and something to do
# at a time ("take the pizza out in 10 minutes"), which is a reminder, not a memory.
_COURTESY = {"please", "thanks", "thank", "you", "for", "me", "too", "as", "well", "next", "time", "jarvis", "sir",
             "ok", "okay", "alright", "later", "now", "also", "and", "cheers", "the", "future"}
# A courtesy after the fact is not part of it, once a comma or a full stop sets it apart: ", thanks", ", please",
# ". Thank you very much, Jarvis". Without one the words stay: "my dog is called Jarvis".
_AFTER_FACT = re.compile(
    rf"\s*[,.!](?:[\s,.!]*(?:please|thanks|thank you|cheers|(?:very|so) much|a lot|{_NAME}|sir))+$", re.I)
_POINTS_BACK = re.compile(r"(?:he|she|they|it|this|that|these|those|him|her|them|his|its|their)\b", re.I)
_AT_A_TIME = re.compile(r"\bin (?:\d+|an?|half an?|a few|\w+) (?:seconds?|minutes?|mins?|hours?)\b|\bat \d", re.I)
_LIST_MEMORIES = re.compile(r"what do you (?:remember|know)(?: about me)?|what have you remembered(?: about me)?")
_FORGET = re.compile(rf"^[\s,.!]*(?:(?:hey |ok |okay )?{_NAME}[\s,.!]+)?(?:please[\s,]+)?forget[\s,]+"
                     r"(?:(?:that|about)[\s,]+)?(?P<which>[^?]+?)[\s.!]*$", re.I)
_NOT_A_MEMORY = re.compile(r"\b(?:timers?|reminders?|alarms?)\b", re.I)  # "forget the pasta timer": cancel it


def _only_courtesy(said: str) -> bool:
    return set(re.findall(r"[a-z]+", re.sub(rf"\b{_NAME}", "jarvis", said.lower()))) <= _COURTESY


def _memory_command(text: str) -> tuple[str, dict] | None:
    m = _REMEMBER.match(text)
    if m:
        fact = m.group("fact").strip()
        if _only_courtesy(fact) or _POINTS_BACK.match(fact) or _AT_A_TIME.search(fact):
            return None
        return "remember", {"fact": _AFTER_FACT.sub("", fact)}
    m = _FORGET.match(text)
    if m:
        which = m.group("which").strip()
        if _only_courtesy(which) or _POINTS_BACK.match(which) or _NOT_A_MEMORY.search(which):
            return None  # "forget it" is a stop; "his birthday" needs the AI to know who he is
        return "forget", {"which": which}
    if _LIST_MEMORIES.fullmatch(_normalize(text)):
        return "list_memories", {}
    return None


# --- the PC ----------------------------------------------------------------------------------
# Whole phrases only, so a misheard word can't lock the PC; anything else about the PC goes to the AI.
_PC = r"(?:the |my |this )?(?:pc|computer|laptop)"
_PC_VOLUME = r"(?:the |my )?(?:pc|computer|system) volume"
_LEVEL = (rf"(?P<n>\d+|zero|(?:a |one )?hundred|(?:{'|'.join(_TENS)})(?: (?:{'|'.join(_ONES)}))?|{'|'.join(_TEENS)}"
          rf"|{'|'.join(_ONES)})")
_LOCK = re.compile(rf"lock (?:{_PC}|(?:the |my )?screen)(?: now)?")
_MUTE = re.compile(rf"(?P<verb>mute|unmute) {_PC}")
_PC_STEP = re.compile(rf"{_PC_VOLUME} (?P<a>up|down)|turn {_PC_VOLUME} (?P<b>up|down)|turn (?P<c>up|down) {_PC_VOLUME}")
_PC_LEVEL = re.compile(rf"(?:set )?{_PC_VOLUME} (?:to )?{_LEVEL}(?: percent)?")
_PC_ASK = re.compile(rf"(?:what's|what is) {_PC_VOLUME}(?: at)?")


def _pc_command(t: str) -> tuple[str, dict] | None:
    if _LOCK.fullmatch(t):
        return "lock_pc", {}
    m = _MUTE.fullmatch(t)
    if m:
        return "pc_volume", {"mute": m.group("verb") == "mute"}
    m = _PC_STEP.fullmatch(t)
    if m:
        return "pc_volume", {"step": m.group("a") or m.group("b") or m.group("c")}
    m = _PC_LEVEL.fullmatch(t)
    if m:
        n = m.group("n")
        level = 0 if n == "zero" else 100 if n.endswith("hundred") else _number(n)
        return "pc_volume", {"level": level}
    if _PC_ASK.fullmatch(t):
        return "pc_volume", {}
    return None


_GOOD_MORNING = rf"good morning(?: (?:{_NAME}|sir))?"
_BRIEFING = re.compile(
    _GOOD_MORNING +
    r"|(?:give me |read me )?(?:my |the |today's )?(?:morning |daily )?briefing"
    r"|brief me"
    r"|(?:what's|what is) on (?:for )?today"
    r"|(?:what's|what does) my day look like")


def just_good_morning(text: str) -> bool:
    """A bare "good morning": once today's briefing was given, a greeting rather than asking for it again."""
    return re.fullmatch(_GOOD_MORNING, _normalize(text)) is not None


# --- weather ---------------------------------------------------------------------------------
# The place is what follows "in"/"for", up to where a time or a courtesy begins: "in Tallinn right now", "in Tallinn
# at the moment", "in Tallinn, thanks". "In the morning" or "for the weekend" is a time and no place at all.
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_A_TIME = (rf"(?:(?:the|this|next|{_NUM}) )*(?:mornings?|afternoons?|evenings?|nights?|weekends?|weeks?|days?|hours?"
           rf"|minutes?|months?|moment|next|coming|rest|few|{_DAY}|today|tomorrow|tonight|now|later|me)\b")
_PLACE_ENDS = (rf"(?:today|tomorrow|tonight|now|right|like|later|currently|looking|going|this|next|then|at|{_DAY}"
               rf"|(?:on|in|for|over|during) {_A_TIME}|please|thanks|thank you|cheers|sir|{_NAME})\b")
_PLACE = re.compile(rf"\b(?:in|for) (?!{_A_TIME})((?:(?!{_PLACE_ENDS})\w+ ?)+)")


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_RAINY = {"rain", "snow", "rainy", "snowy", "raining", "snowing"}  # "will it rain on Saturday": weather only with a day


def _longer_range(words: list[str]) -> str | None:
    """The `when` for a weather question about more than today: a weekday, "weekend" or "week"; else None."""
    for word in words:
        if word in _WEEKDAYS:
            return word
    if "weekend" in words:
        return "weekend"
    return "week" if "week" in words else None


def _asks_if_it_rains(words: list[str]) -> bool:
    """"will it rain", "is it going to snow": "it" and then a rain word, so "play rain on Friday" is no question."""
    return "it" in words and any(w in _RAINY for w in words[words.index("it"):])


# --- projects --------------------------------------------------------------------------------
_P_LEAD = re.compile(rf"^\s*(?:(?:hey|ok|okay)\s+)?(?:{_NAME}\s*[,.!]?\s*)?(?:(?:please|can you|could you)\s+)?", re.I)
_P_OPEN = re.compile(r"(?:open|start|switch to|go to|load)(?: the| my| a| an)? project(?: called| named)? (?P<name>.+)", re.I)
_P_OPEN_AFTER = re.compile(r"(?:open|switch to)(?: the| my| a| an)? (?P<name>.+?) project", re.I)
_P_CLOSE = re.compile(r"(?:close|leave|exit|end)(?: the| this)? project", re.I)
_P_LIST = re.compile(r"(?:(?:which|what) projects (?:do i have|are there)|(?:list|show)(?: my)? projects)", re.I)


# An unknown name with one of these words is a sentence, not a name: "open project boat and make the hull longer".
_P_JOINERS = {"and", "then", "in", "with", "for", "to", "that", "which"}
_P_MAX_WORDS = 3


def _project_command(text: str, projects: Callable[[], list[str]] | None = None) -> tuple[str, dict] | None:
    """Open, close or list projects, only when the sentence is nothing but the command. An existing project's name
    always opens it; an unknown one only when it is plausibly a name (one to three words, no joining word, not a
    filler word). Anything else goes to the AI, which has the project tool and can do the rest of the request."""
    t = _P_LEAD.sub("", text.replace("\u2019", "'"), count=1)
    t = re.sub(r"[\s.,!?]+$", "", t)
    if _P_CLOSE.fullmatch(t):
        return "project", {"action": "close"}
    if _P_LIST.fullmatch(t):
        return "project", {"action": "list"}
    for pattern in (_P_OPEN, _P_OPEN_AFTER):
        m = pattern.fullmatch(t)
        if m:
            name = " ".join(m.group("name").strip(" .,!?").split())
            if not name:
                return None
            try:
                known = list(projects()) if projects is not None else []
            except Exception:  # noqa: BLE001 - a store that can't be read: judge the name by its words
                known = []
            if any(name.casefold() == k.casefold() for k in known):
                return "project", {"action": "open", "name": name}
            words = name.lower().split()
            if len(words) > _P_MAX_WORDS or _P_JOINERS.intersection(words):
                return None
            try:
                check_name(name)
            except ValueError:
                return None
            return "project", {"action": "open", "name": name}
    return None


def match(text: str, projects: Callable[[], list[str]] | None = None) -> tuple[str, dict] | None:
    """Map a short spoken command to (tool_name, args), or None. `projects` gives the existing project names (asked
    only for an open-project command)."""
    project = _project_command(text, projects)
    if project:
        return project
    memory = _memory_command(text)
    if memory:
        return memory
    t = _normalize(text)
    if _BRIEFING.fullmatch(t):
        return "morning_briefing", {}
    timer = _timer_command(t)
    if timer:
        return timer
    pc = _pc_command(t)
    if pc:
        return pc
    for pattern, name, args in _PATTERNS:
        if pattern.fullmatch(t):
            return name, dict(args)
    words = t.split()
    longer = _longer_range(words)
    if len(words) <= 8 and ("weather" in words or (longer and _asks_if_it_rains(words))):
        when = "tomorrow" if "tomorrow" in words else "today" if "today" in words else longer or "now"
        args: dict = {"when": when}
        city = _PLACE.search(t)
        if city:
            args["location"] = city.group(1).strip()
        return "get_weather", args
    return None
