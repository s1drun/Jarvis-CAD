import pytest

from jarvis.fallback import brain_switch, match, restriction_switch


@pytest.mark.parametrize("text,expected", [
    ("pause the music", ("spotify_pause", {})),
    ("Pause.", ("spotify_pause", {})),
    ("stop the music", ("spotify_pause", {})),
    ("resume", ("spotify_resume", {})),
    ("skip", ("spotify_next", {})),
    ("next song", ("spotify_next", {})),
    ("previous track", ("spotify_previous", {})),
    ("turn it up", ("spotify_volume", {"step": "up"})),
    ("volume down", ("spotify_volume", {"step": "down"})),
    ("weather tomorrow", ("get_weather", {"when": "tomorrow"})),
    ("give me the weather report", ("get_weather", {"when": "now"})),
    ("Hey Jarvis, what's the weather today?", ("get_weather", {"when": "today"})),
    ("what's 2+2", None),
    ("play daft punk", None),
    ("why does the weather change so much in spring compared to autumn in northern europe", None),
])
def test_fallback_patterns(text, expected):
    assert match(text) == expected


def test_weather_with_city():
    assert match("weather in Tallinn") == ("get_weather", {"when": "now", "location": "tallinn"})
    assert match("what's the weather in new york tomorrow") == (
        "get_weather", {"when": "tomorrow", "location": "new york"})


@pytest.mark.parametrize("text", [
    "what's the weather in Tallinn right now", "What's the weather in Tallinn like?",
    "weather in Tallinn at the moment", "how's the weather in Tallinn looking", "weather in Tallinn at 5", "the weather in Tallinn tonight",
    "What's the weather in Tallinn, Jarvis?", "weather in Tallinn, thanks", "weather in Tallinn please, sir"])
def test_weather_city_ends_where_the_city_ends(text):
    assert match(text) == ("get_weather", {"when": "now", "location": "tallinn"})


@pytest.mark.parametrize("text", [
    "weather in the morning", "what's the weather in an hour", "weather for the next few days",
    "what's the weather for me"])
def test_weather_at_a_time_has_no_city(text):
    assert match(text) == ("get_weather", {"when": "now"})


@pytest.mark.parametrize("text, when", [
    ("weather this week", "week"), ("weather for the week", "week"), ("what's the weather this week", "week"),
    ("weekend weather", "weekend"), ("weather for the weekend", "weekend"), ("weather this weekend", "weekend"),
    ("weather on Friday", "friday"), ("weather for Friday", "friday"), ("what's the weather on Monday", "monday"),
    ("will it rain on Saturday", "saturday"), ("will it snow on Sunday", "sunday"),
    ("is it going to rain this weekend", "weekend"), ("will it rain this week", "week"),
    ("weather tomorrow", "tomorrow"), ("weather today", "today"),
])
def test_weather_for_longer_than_a_day(text, when):
    assert match(text) == ("get_weather", {"when": when})


def test_weather_for_longer_than_a_day_with_a_city():
    assert match("weather in Tallinn this week") == ("get_weather", {"when": "week", "location": "tallinn"})
    assert match("weather in Tallinn on Friday") == ("get_weather", {"when": "friday", "location": "tallinn"})
    assert match("weather in Tallinn for the weekend") == (
        "get_weather", {"when": "weekend", "location": "tallinn"})
    assert match("will it rain on Saturday in Tallinn") == (
        "get_weather", {"when": "saturday", "location": "tallinn"})


@pytest.mark.parametrize("text", ["will it rain", "it will rain on Saturday if you ask me about the weather "
                                  "for the whole of next week", "who sings rain on me", "play rain on friday",
                                  "it is friday"])
def test_a_day_alone_or_rain_alone_is_no_weather_question(text):
    assert match(text) is None


def test_weather_city_names_stay_whole():
    assert match("weather in Nowra") == ("get_weather", {"when": "now", "location": "nowra"})
    assert match("weather in Stoke-on-Trent tomorrow") == (
        "get_weather", {"when": "tomorrow", "location": "stoke on trent"})
    assert match("weather in The Hague today") == ("get_weather", {"when": "today", "location": "the hague"})
    assert match("weather for today in Tallinn") == ("get_weather", {"when": "today", "location": "tallinn"})
    assert match("weather for the weekend in Tallinn") == (
        "get_weather", {"when": "weekend", "location": "tallinn"})


import pytest  # noqa: E402

from jarvis.fallback import is_stop_phrase  # noqa: E402


@pytest.mark.parametrize("text", ["Stop.", "stop talking", "Jarvis, stop!", "Hey Jarvis stop", "okay that's enough",
                                  "Shut up.", "never mind", "Nevermind.", "Be quiet please", "enough", "cancel that"])
def test_stop_phrases(text):
    assert is_stop_phrase(text)


@pytest.mark.parametrize("text", ["stop the music", "pause", "what's the weather", "don't stop",
                                  "can you stop the song", "thank you", ""])
def test_not_stop_phrases(text):
    assert not is_stop_phrase(text)


@pytest.mark.parametrize("text", ["Stop, stop.", "Stop. Stop. Stop.", "Okay, Jarvis, stop.", "Stop it now.",
                                  "No, stop.", "Wait, stop.", "Enough, enough.", "Stop, Jarvis, stop!",
                                  "okay Jervis stop", "No, no, stop talking.", "Okay, okay, that's enough.",
                                  "Hey, stop it!", "Just stop.", "Okay, please stop now, thanks."])
def test_natural_stop_wordings(text):
    assert is_stop_phrase(text)


@pytest.mark.parametrize("text", ["stop, stop the music", "No, stop the music.", "Okay, Jarvis, stop the song.",
                                  "stop it now and play jazz", "stop the timer", "wait", "no", "okay", "no thanks",
                                  "just pause it", "wait, what?", "don't stop, stop"])
def test_requests_with_stop_in_them_are_not_stop_phrases(text):
    assert not is_stop_phrase(text)


from jarvis.fallback import is_end_phrase  # noqa: E402


@pytest.mark.parametrize("text", ["Thanks.", "Thank you, Jarvis.", "that's all", "That's it, thanks.", "No.",
                                  "no thanks", "Nothing.", "I'm good", "bye", "Stop.", "never mind", "cheers",
                                  "Thanks, Javis.", "thank you jervis"])  # Whisper mishears the name
def test_end_phrases(text):
    assert is_end_phrase(text)


@pytest.mark.parametrize("text", ["and tomorrow?", "thanks, what about Tallinn?", "no, I meant Tallinn",
                                  "play something else", ""])
def test_not_end_phrases(text):
    assert not is_end_phrase(text)


@pytest.mark.parametrize("text", [
    "go local", "Jarvis, go local.", "local mode", "Switch to local.", "switch to local mode", "switch to local AI",
    "switch to local model", "use the local AI", "use local model", "Turn on local mode", "enable local mode",
    "please go local", "Switch to the local AI.", "switch to the local model", "switch to the local mode"])
def test_switch_to_local(text):
    assert brain_switch(text) == "local"


@pytest.mark.parametrize("text", [
    "back to the API", "Back to Claude.", "go back to the API", "go back to Claude", "switch to the API",
    "switch back to Claude", "switch to cloud", "switch back to online", "API mode", "A.P.I. mode", "online mode",
    "go online", "turn off local mode", "disable local mode", "exit local mode", "leave local mode",
    "Hey Jarvis, back to Claude please"])
def test_switch_to_api(text):
    assert brain_switch(text) == "api"


@pytest.mark.parametrize("text", [
    "what's the local weather", "go back", "back", "go back to the last song", "local", "is local mode on",
    "tell me about local mode", "go back to the api docs", "play local radio", ""])
def test_not_a_switch(text):
    assert brain_switch(text) is None


@pytest.mark.parametrize("text", [
    "Okay, thanks for that, but can we change it to local AI mode now?",
    "I wanna change it to local mode", "can you switch to local mode please", "could you go into local mode",
    "Jarvis, can you turn on the local AI now", "let's use the local model instead", "put it in local mode, thanks",
    "Okay Jarvis, can you please switch to local mode", "So, I'd like you to go into local mode now"])
def test_switch_to_local_in_a_longer_sentence(text):
    assert brain_switch(text) == "local"


@pytest.mark.parametrize("text", [
    "Okay, can we change it back to Claude now?", "can you switch back to the API please",
    "I want to go back to online mode", "let's turn off local mode now",
    "Alright, let's just go back to the API", "Right, would you switch back to Claude, please",
    "I think we should go back to Claude"])
def test_switch_to_api_in_a_longer_sentence(text):
    assert brain_switch(text) == "api"


@pytest.mark.parametrize("text", [
    "don't switch to local mode", "do not go back to Claude", "what is local mode for",
    "can you change the song to local radio", "go to local news", "switch the music back to the last song",
    "can we go back to the API docs", "what does Claude Debussy sound like"])
def test_not_a_switch_in_a_longer_sentence(text):
    assert brain_switch(text) is None


@pytest.mark.parametrize("text", [
    "Does this go to the cloud?", "Do my questions go to the API?", "Did you switch back to Claude?",
    "Are you set to local mode?", "I didn't ask you to switch to local mode", "you shouldn't switch to local mode",
    "There's no need to switch to local mode", "Why would you switch to local mode?",
    "How can we switch to local mode?", "What if I want to go back to Claude?", "Should I switch to local mode?",
    "I heard you can switch to local mode", "Remind me to switch back to Claude", "My photos go to the cloud",
    "He said we should move it to the cloud"])
def test_a_question_or_a_remark_about_the_modes_is_not_a_switch(text):
    assert brain_switch(text) is None  # switching by accident is an anti-goal: when in doubt, don't


@pytest.mark.parametrize("text", [
    "Okay, go local.", "go local now", "Let's go local", "local mode now", "Never mind, switch to local mode",
    "Alright, local mode please", "ok go local then", "Nevermind, go local", "Okay Jarvis, let's go local now"])
def test_switch_to_local_with_a_word_or_two_around_the_phrase(text):
    assert brain_switch(text) == "local"


@pytest.mark.parametrize("text", [
    "back to Claude now", "Okay, back to Claude", "go online now", "use Claude", "Use the API.",
    "Alright, back to the API then", "Never mind, go back to Claude", "let's use Claude", "ok, API mode please"])
def test_switch_to_api_with_a_word_or_two_around_the_phrase(text):
    assert brain_switch(text) == "api"


@pytest.mark.parametrize("text", [
    "are we back to Claude now", "is it local mode now", "why not go local", "never go local", "Okay, don't go local",
    "never mind, don't go back to Claude", "should I use Claude", "do you use Claude?", "what is API mode then",
    "No local mode!", "no API mode", "never mind", "not local mode now", "okay"])
def test_a_short_phrase_in_a_question_or_a_negation_is_not_a_switch(text):
    assert brain_switch(text) is None


def test_spotify_back_phrases_unchanged():
    assert match("go back") == ("spotify_previous", {}) and match("back") == ("spotify_previous", {})


# --- timers and reminders ----------------------------------------------------------------------
@pytest.mark.parametrize("text, minutes", [
    ("Set a timer for 10 minutes.", 10), ("timer for 5 minutes", 5), ("set timer 3 mins", 3),
    ("Start a 5 minute timer", 5), ("a 5-minute timer please", 5), ("10 minute timer", 10),
    ("set a timer for an hour", 60), ("timer for half an hour", 30), ("set a timer for 90 seconds", 1.5),
    ("set a timer for one hour and 30 minutes", 90), ("timer for an hour and a half", 90),
    ("set a timer for twenty five minutes", 25), ("set a timer for two and a half minutes", 2.5),
    ("Jarvis, set a timer for 2 hours", 120), ("timer for 45 secs", 0.75), ("set a timer for a minute", 1),
    ("make a timer for ten minutes", 10), ("set a timer for 1 hr", 60),
])
def test_unlabeled_timer(text, minutes):
    assert match(text) == ("set_timer", {"minutes": minutes, "label": None})


@pytest.mark.parametrize("text", [
    "set a pasta timer for 10 minutes", "set a timer", "timer", "what time is it", "set a timer for minutes",
    "how many minutes in an hour", "remind me in 10 minutes to check the oven",
])
def test_not_a_simple_timer(text):
    hit = match(text)
    assert hit is None or hit[0] != "set_timer"


@pytest.mark.parametrize("text, which", [
    ("cancel the timer", "timer"), ("Stop the timer.", "timer"), ("turn off the timer", "timer"),
    ("cancel my reminder", "reminder"), ("cancel all timers", "all timers"), ("delete my reminders", "all reminders"),
    ("cancel all reminders", "all reminders"), ("clear all timers", "all timers"),
    ("cancel all timers and reminders", "all"), ("delete the reminders and timers", "all"),
])
def test_cancel_timers(text, which):
    assert match(text) == ("cancel_reminder", {"which": which})


@pytest.mark.parametrize("text", [
    "stop everything", "stop all", "clear all", "delete all", "remove all", "turn off everything",
    "cancel everything", "cancel all",
])
def test_all_or_everything_without_timers_named_cancels_nothing(text):
    hit = match(text)
    assert hit is None or hit[0] != "cancel_reminder"


@pytest.mark.parametrize("text", [
    "what timers do I have", "Which reminders are set?", "how much time is left", "how long is left on the timer",
    "what's left on the timer", "do I have any reminders", "list my timers", "time left on the timer",
    "are there any timers running",
])
def test_list_timers(text):
    assert match(text) == ("list_reminders", {})


@pytest.mark.parametrize("text, minutes", [
    ("snooze", None), ("Snooze it.", None), ("snooze for 5 minutes", 5), ("snooze the reminder for an hour", 60),
    ("remind me again in 15 minutes", 15), ("remind me again", None),
    ("snooze 5 minutes", 5), ("snooze it for 5", 5), ("5 more minutes", 5), ("give me five more minutes", 5),
    ("ten more minutes please", 10), ("Snooze for twenty.", 20),
])
def test_snooze(text, minutes):
    assert match(text) == ("snooze_reminder", {"minutes": minutes})


def test_music_commands_unchanged():
    assert match("stop") == ("spotify_pause", {})
    assert match("stop the music") == ("spotify_pause", {})


# --- memory ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, fact", [
    ("Remember that my sister is called Anna.", "my sister is called Anna"),
    ("Jarvis, remember that I take my coffee black", "I take my coffee black"),
    ("hey jarvis please remember that the bins go out on Tuesdays!", "the bins go out on Tuesdays"),
    ("Remember that Mart's birthday is on 3 March", "Mart's birthday is on 3 March"),
])
def test_remember_that(text, fact):
    assert match(text) == ("remember", {"fact": fact})


@pytest.mark.parametrize("text, fact", [
    ("Remember that my sister is called Anna, thanks.", "my sister is called Anna"),
    ("Remember that I parked on level 3, please.", "I parked on level 3"),
    ("Remember that my sister is called Anna, thank you Jarvis.", "my sister is called Anna"),
    ("Remember that I like tea, Jarvis.", "I like tea"),
    ("Remember that I like tea, thanks, Javis.", "I like tea"),
    ("Remember that I like tea, thanks a lot.", "I like tea"),
    ("Jarvis, remember that the bins go out on Tuesdays. Thank you very much, sir!", "the bins go out on Tuesdays"),
])
def test_remember_that_leaves_the_courtesies_out(text, fact):
    assert match(text) == ("remember", {"fact": fact})


@pytest.mark.parametrize("text, fact", [
    ("Remember that my dog is called Jarvis", "my dog is called Jarvis"),
    ("Remember that merci means thank you.", "merci means thank you"),
    ("Remember that the magic word is please", "the magic word is please"),
    ("Remember that Mart, my brother, lives in Tartu", "Mart, my brother, lives in Tartu"),
])
def test_remember_that_keeps_a_fact_that_ends_in_such_a_word(text, fact):
    assert match(text) == ("remember", {"fact": fact})


@pytest.mark.parametrize("text", [
    "do you remember that?", "remember that time we went to Paris", "remember to buy milk",
    "remember my sister's name is Anna", "Remember that?", "I remember that song",
])
def test_not_a_remember_command(text):
    hit = match(text)
    assert hit is None or hit[0] != "remember"


@pytest.mark.parametrize("text", [
    "what do you remember", "What do you remember about me?", "what do you know about me",
    "Jarvis, what have you remembered about me",
])
def test_list_memories(text):
    assert match(text) == ("list_memories", {})


@pytest.mark.parametrize("text", ["Remember that, thanks.", "Remember that for me.", "Remember that please",
                                  "Remember that too.", "remember that as well", "Please remember that for next time.",
                                  "Jarvis, remember that, thank you Jarvis."])
def test_remember_that_pointing_back_goes_to_the_ai(text):
    assert match(text) is None  # the AI knows what "that" was; the keyword path would keep "thanks"


@pytest.mark.parametrize("text", ["Remember that she likes horses.", "remember that her name is Anna",
                                  "Remember that it's on Friday",
                                  "Remember that I need to take the pizza out in 10 minutes",
                                  "remember that I have the dentist at 7",
                                  "Remember that guy from the party last week"])
def test_remember_that_needing_context_goes_to_the_ai(text):
    assert match(text) is None  # who "she" is, or a reminder rather than a memory: the AI decides


@pytest.mark.parametrize("text, which", [
    ("Forget my sister's name.", "my sister's name"), ("Jarvis, forget the coffee thing", "the coffee thing"),
    ("please forget that my sister is called Anna", "my sister is called Anna"),
    ("forget about my birthday", "my birthday"), ("Forget everything.", "everything"),
])
def test_forget(text, which):  # instant and sure: a local model may say it forgot without calling the tool
    assert match(text) == ("forget", {"which": which})


@pytest.mark.parametrize("text", ["forget it", "Forget about it.", "forget that", "Forget that, thanks.",
                                  "forget his birthday", "forget the pasta timer", "forget my reminders",
                                  "don't forget the milk", "never mind, forget it"])
def test_not_a_forget_command(text):
    hit = match(text)
    assert hit is None or hit[0] != "forget"  # a stop, "who is he?", or a timer: not the keyword path


# --- the PC ----------------------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("lock the PC", ("lock_pc", {})),
    ("Jarvis, lock my computer please.", ("lock_pc", {})),
    ("lock the screen", ("lock_pc", {})),
    ("lock the pc now", ("lock_pc", {})),
    ("mute the PC", ("pc_volume", {"mute": True})),
    ("Unmute the computer.", ("pc_volume", {"mute": False})),
    ("PC volume up", ("pc_volume", {"step": "up"})),
    ("turn the computer volume down", ("pc_volume", {"step": "down"})),
    ("turn up the system volume", ("pc_volume", {"step": "up"})),
    ("set the PC volume to 30%", ("pc_volume", {"level": 30})),
    ("set the computer volume to thirty percent", ("pc_volume", {"level": 30})),
    ("PC volume 50", ("pc_volume", {"level": 50})),
    ("set the pc volume to eighty five", ("pc_volume", {"level": 85})),
    ("set the pc volume to zero", ("pc_volume", {"level": 0})),
    ("set the pc volume to a hundred percent", ("pc_volume", {"level": 100})),
    ("what's the PC volume?", ("pc_volume", {})),
])
def test_pc_commands(text, expected):
    assert match(text) == expected


@pytest.mark.parametrize("text", ["lock", "lock the door", "mute", "unmute", "how do I lock the pc",
                                  "don't lock the pc", "lock the pc when the download finishes",
                                  "set the pc volume to a", "volume up", "turn it down"])
def test_not_a_pc_command(text):
    hit = match(text)
    assert hit is None or not hit[0].startswith(("lock_pc", "pc_volume"))


def test_seventy_and_eighty_are_numbers():
    assert match("an eighty minute timer") == ("set_timer", {"minutes": 80, "label": None})
    assert match("set the pc volume to seventy") == ("pc_volume", {"level": 70})


@pytest.mark.parametrize("text", ["Good morning, Jarvis.", "good morning", "morning briefing", "Brief me.",
                                  "give me my briefing", "Jarvis, give me the morning briefing please",
                                  "what's on today", "what's my day look like"])
def test_morning_briefing_phrases(text):
    assert match(text) == ("morning_briefing", {})


@pytest.mark.parametrize("text", ["good morning, what's the weather in Paris", "what's on tv today",
                                  "brief me on the news"])
def test_not_the_morning_briefing(text):
    hit = match(text)
    assert hit is None or hit[0] != "morning_briefing"


from jarvis.fallback import just_good_morning  # noqa: E402


@pytest.mark.parametrize("text", ["Good morning, Jarvis.", "good morning", "Jarvis, good morning, sir."])
def test_just_good_morning(text):
    assert just_good_morning(text)


@pytest.mark.parametrize("text", ["morning briefing", "brief me", "what's on today", "good morning, brief me",
                                  "good night"])
def test_not_just_good_morning(text):
    assert not just_good_morning(text)


# --- yes, for the calendar's "Remove ..., sir?" ------------------------------------------------
from jarvis.fallback import is_yes  # noqa: E402


@pytest.mark.parametrize("text", ["yes", "Yes.", "yeah", "yes please", "do it", "sure", "go ahead", "remove it",
                                  "yes, remove it", "yep", "Yes, sir.", "yes do it", "Jarvis, yes."])
def test_is_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize("text", ["no", "yes but not that one", "what?", "play music", "", "not sure",
                                  "sure, but first the weather"])
def test_is_not_yes(text):
    assert not is_yes(text)


@pytest.mark.parametrize("text", ["turn local mode on", "Turn the local mode on.", "turn on the local AI"])
def test_turn_local_mode_on(text):
    assert brain_switch(text) == "local"


# --- the name, misheard: Whisper writes "Javis", "Jervis", "Jarvie" ----------------------------
@pytest.mark.parametrize("text", ["Javis, stop.", "Stop, Jervis.", "Jarvie, stop!", "Hey Javis, that's enough"])
def test_stop_with_a_misheard_name(text):
    assert is_stop_phrase(text)


@pytest.mark.parametrize("text", ["Yes, Javis.", "Jervis, yes.", "yes please, Jarvie"])
def test_yes_with_a_misheard_name(text):
    assert is_yes(text)


def test_end_phrase_with_a_misheard_name():
    assert is_end_phrase("Thanks, Jarvie.") and is_end_phrase("Javis, that's all")


@pytest.mark.parametrize("text, mode", [
    ("Javis, go local", "local"), ("Go local, Jervis.", "local"), ("Okay Javis, can you switch to local mode", "local"),
    ("Jervis, back to Claude", "api"), ("switch back to the API, Javis", "api")])
def test_switch_with_a_misheard_name(text, mode):
    assert brain_switch(text) == mode


@pytest.mark.parametrize("text, expected", [
    ("Jervis, pause", ("spotify_pause", {})),
    ("Javis, lock the PC", ("lock_pc", {})),
    ("Jarvie, set a timer for 10 minutes", ("set_timer", {"minutes": 10, "label": None})),
    ("Hey Javis, what's the weather in Tallinn", ("get_weather", {"when": "now", "location": "tallinn"})),
    ("Javis, remember that I take my coffee black", ("remember", {"fact": "I take my coffee black"})),
    ("Jervis, forget the coffee thing", ("forget", {"which": "the coffee thing"})),
    ("Javis, what do you remember about me", ("list_memories", {})),
    ("Good morning, Javis.", ("morning_briefing", {})),
])
def test_keyword_commands_with_a_misheard_name(text, expected):
    assert match(text) == expected


def test_misheard_name_in_the_courtesies():
    assert just_good_morning("Good morning, Javis.")
    assert match("Remember that, thank you Javis.") is None  # for the AI, as with the name heard right
    assert match("Forget that, thanks Jervis.") is None


@pytest.mark.parametrize("text", ["java", "I like Bon Jovi", "jive"])
def test_not_the_name(text):
    assert not is_stop_phrase(f"{text}, stop") and not is_yes(f"yes, {text}")


@pytest.mark.parametrize("text", [
    "I need to go online", "I gotta go online", "I have to go online now", "I want to use the API",
    "I need to use the cloud", "so I have to use Claude", "I'd like to go online", "Will you use Claude",
    "I think we should use the api", "I need to go local", "I want to use the local model",
    "I have to go local now", "Will you go local",
])
def test_statements_about_a_mode_do_not_switch_the_brain(text):
    assert brain_switch(text) is None


@pytest.mark.parametrize("text, expected", [
    ("go local", "local"), ("Okay, go local", "local"), ("Go local now", "local"), ("Let's go local", "local"),
    ("Local mode now", "local"), ("Never mind, switch to local mode", "local"), ("switch to local mode", "local"),
    ("can you switch to Claude", "api"), ("Back to Claude now", "api"), ("Okay, back to Claude", "api"),
    ("Use Claude", "api"), ("go online", "api"), ("Let's go online", "api"),
])
def test_commands_still_switch_the_brain(text, expected):
    assert brain_switch(text) == expected


@pytest.mark.parametrize("text,mode", [
    ("Go local AI mode.", "local"), ("go local mode", "local"), ("Local AI mode.", "local"), ("go local AI", "local"),
    ("go local model", "local"), ("Go Locally mode.", "local"), ("Local AI, please.", "local"), ("Okay, local AI mode now.", "local"),
    ("Back to Claude mode.", "api"), ("Claude mode.", "api"), ("Cloud mode, please.", "api"),
    ("Go back to the Claude mode.", "api"),
])
def test_mode_names_with_ai_or_mode_in_them_switch(text, mode):
    # The owner said "Go local AI mode." and Jarvis answered that he couldn't switch.
    assert brain_switch(text) == mode


@pytest.mark.parametrize("text", [
    "Does the local AI mode work?", "Local AI mode is slow.", "I don't want local AI mode.",
    "Is Claude mode faster?", "Claude mode was better.",
])
def test_remarks_about_these_modes_still_switch_nothing(text):
    assert brain_switch(text) is None


@pytest.mark.parametrize("said,name", [
    ("Open project boat.", "boat"), ("Jarvis, open project Boat Hull.", "Boat Hull"),
    ("open the project called gearbox", "gearbox"), ("switch to project clock", "clock"),
    ("open the boat project", "boat"), ("Hey Jarvis, please open project Mäe-paat!", "Mäe-paat")])
def test_open_project_keyword_strips_wake_word_and_punctuation(said, name):
    assert match(said) == ("project", {"action": "open", "name": name})


@pytest.mark.parametrize("said", ["close the project", "Close project.", "leave the project", "exit project"])
def test_close_project_keyword(said):
    assert match(said) == ("project", {"action": "close"})


@pytest.mark.parametrize("said", ["Which projects do I have?", "what projects do i have", "list my projects",
                                  "show projects"])
def test_list_projects_keyword(said):
    assert match(said) == ("project", {"action": "list"})


@pytest.mark.parametrize("said", ["open project", "open the project", "tell me about the boat project",
                                  "open notepad"])
def test_not_project_commands(said):
    hit = match(said)
    assert hit is None or hit[0] != "project"


# --- the project keywords take only a sentence that is nothing but the command ------------------------------------
@pytest.mark.parametrize("said", [
    "open project boat and make the hull two metres long", "open the SolidWorks project", "open my last project",
    "switch to the next project", "go to project settings", "open project boat then add a keel",
    "open project boat with the oak keel", "open the project for the gearbox", "open project hull to the drawing",
    "open project boat that I made", "open project boat which has the keel", "open project boat in SolidWorks",
    "open the project file", "open the project folder", "open the CAD project", "open the current project",
    "open a new project", "open the previous project", "open project one two three four",
    "close the project file in SolidWorks", "close the project window", "which projects do I have in SolidWorks",
])
def test_project_keywords_leave_ordinary_sentences_to_the_ai(said):
    hit = match(said, projects=lambda: ["boat"])
    assert hit is None or hit[0] != "project"


@pytest.mark.parametrize("said,name", [
    ("open project boat", "boat"), ("open the project boat", "boat"), ("open project livecheck boat",
                                                                       "livecheck boat"),
    ("open project big red boat", "big red boat")])
def test_plain_project_commands_still_work(said, name):
    assert match(said, projects=lambda: []) == ("project", {"action": "open", "name": name})


@pytest.mark.parametrize("said,expected", [("close the project", "close"), ("which projects do I have", "list")])
def test_plain_close_and_list_still_work(said, expected):
    assert match(said, projects=lambda: ["boat"]) == ("project", {"action": expected})


def test_an_existing_project_name_always_matches_whatever_its_words():
    names = ["boat and trailer for the lake"]
    assert match("open project boat and trailer for the lake", projects=lambda: names) == (
        "project", {"action": "open", "name": "boat and trailer for the lake"})
    assert match("open project boat and trailer for the lake", projects=lambda: []) is None


def test_the_project_names_are_read_only_for_an_open_command():
    asked = []
    match("pause", projects=lambda: asked.append(1) or [])
    match("close the project", projects=lambda: asked.append(1) or [])
    assert asked == []


@pytest.mark.parametrize("text", ["Go unrestricted.", "Unrestricted mode", "go un-restricted", "Jarvis, go unrestricted please",
                                  "switch to unrestricted mode", "can you switch to the unrestricted model now?",
                                  "turn on unrestricted mode", "turn unrestricted mode on", "use the unrestricted model",
                                  "okay, uncensored mode", "go local unrestricted",
                                  "unrestricted mode on", "unrestricted local mode", "use the local unrestricted model",
                                  "switch to an unrestricted model", "switch it to unrestricted",
                                  "put it in unrestricted mode", "switch the local model to unrestricted",
                                  "I want unrestricted mode"])
def test_go_unrestricted(text):
    assert restriction_switch(text, False) is True and restriction_switch(text, True) is True


@pytest.mark.parametrize("text", ["go restricted", "restricted mode", "turn off unrestricted mode",
                                  "turn unrestricted mode off", "exit unrestricted mode", "okay, leave unrestricted mode",
                                  "unrestricted off", "unrestricted mode off", "get out of unrestricted mode",
                                  "back to restricted", "go back to restricted mode"])
def test_go_restricted(text):
    assert restriction_switch(text, True) is False and restriction_switch(text, False) is False


@pytest.mark.parametrize("text", ["back to normal", "go back to normal, please", "normal mode", "switch to the normal model",
                                  "back to the normal local model", "back to the normal model", "normal local mode",
                                  "use the normal model", "let's get back to normal"])
def test_back_to_normal_means_this_only_while_unrestricted(text):
    assert restriction_switch(text, True) is False and restriction_switch(text, False) is None


@pytest.mark.parametrize("text", ["what is unrestricted mode?", "is the airspace unrestricted?", "don't go unrestricted",
                                  "are you in unrestricted mode", "set the volume back to normal", "go local",
                                  "back to Claude", "explain unrestricted land use", "do not turn off unrestricted mode",
                                  "is unrestricted mode on", "are you unrestricted", "things are back to normal",
                                  "set it back to normal", "move the files to the unrestricted folder", "unrestricted",
                                  "I want normal mode explained"])
def test_talk_about_it_switches_nothing(text):
    assert restriction_switch(text, True) is None
