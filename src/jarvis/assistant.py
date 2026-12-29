"""The voice loop: wake word -> listen -> think -> speak, forever."""

from __future__ import annotations

import logging
import queue
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack

import numpy as np

from jarvis.audio import sounds as default_sounds
from jarvis.audio.recorder import record_utterance
from jarvis.fallback import is_end_phrase, is_stop_phrase
from jarvis.config import Config
from jarvis.private import hold as hold_private
from jarvis.sentences import PageText, shown

log = logging.getLogger(__name__)


class Unnoted(str):
    """A due line that is shown and said but never handed to the brain by the voice loop (the sender decides)."""

APOLOGY = "Sorry sir, something went wrong."
GREETING = "At your service, sir."
FOLLOWUP_S = 10  # how long Jarvis keeps listening for a reply after answering
MIC_TIMEOUT_S = 3.0  # no audio at all from the microphone for this long: its stream has stopped
LOAD_FAILED = "Jarvis couldn't load {what}, so he can't hear you yet. The details are in {log}."
WINDOW_WAIT_S = 10.0  # the brain and the models wait this long for the window to report ready (see run_voice_app)
QUIT_WAIT_S = 10.0  # Quit while a model loads: wait this long for it, then leave it behind
USAGE_WAIT_S = 2.0  # Quit: wait at most this long for the last Claude request's count to be written down


class _MicSilent(Exception):
    """The microphone stopped delivering audio while Jarvis was listening."""


def listen_for_short_phrase(frames):
    """Recorder for "stop" while Jarvis answers: short phrases, quick to end."""
    return record_utterance(frames, silence_s=0.5, max_s=3.0, start_timeout_s=3.0)


def listen_for_followup(frames):
    """Recorder for a reply after an answer: waits up to FOLLOWUP_S for the user to start talking."""
    return record_utterance(frames, start_timeout_s=FOLLOWUP_S)


def _asks_to_cancel(text: str) -> bool:
    """"Cancel" / "cancel that": over an answer it means stop; after one it asks to undo what was just done."""
    return is_stop_phrase(text) and "cancel" in text.lower()


class Assistant:
    def __init__(self, config: Config, mic, wake, transcriber, speaker, brain, spotify,
                 recorder=record_utterance, sounds=default_sounds, stop_recorder=listen_for_short_phrase,
                 followup_recorder=listen_for_followup, hub=None, mic_timeout_s: float = MIC_TIMEOUT_S):
        self.hub = hub  # the interface's event hub, or None (then nothing is published)
        self.chats = None  # jarvis.chats.Chats (set by run_voice_app): the 3-hour rule and "new chat" run through it
        self.show_ui = None  # shows the Jarvis window; set once it exists (a second start of Jarvis uses it)
        self.stop_interface = None  # stops the web interface; set once it runs (Quit uses it)
        self._state = "idle"
        self.config = config
        self.mic = mic
        self.wake = wake
        self.transcriber = transcriber
        self.speaker = speaker
        self.brain = brain
        self.spotify = spotify
        self.recorder = recorder
        self.sounds = sounds
        self.stop_recorder = stop_recorder
        self.followup_recorder = followup_recorder
        self.mic_timeout_s = mic_timeout_s

        self.wake_event = threading.Event()
        self.stop_event = threading.Event()
        self._shutdown = threading.Event()
        self._muted = False  # the only copy: the tray and the page read it here (see set_muted)
        self._paused = False  # the only copy, like _muted
        self._controls_lock = threading.Lock()  # changes of muted / paused are made and announced one at a time
        self._controls_listeners: list[Callable[[], None]] = []
        self.restore_thread: threading.Thread | None = None
        self._turn_id = 0  # only the newest turn may restore the music volume
        self._interrupted = False  # this turn began by cutting off the previous answer
        self._due: list[str] = []  # reminders to say at the next quiet moment
        self._due_lock = threading.Lock()
        self._private_turn: str | None = None  # the private chat the request being handled was heard in, if any
        self._asked_in: str | None = None  # the ordinary chat it was taken into (with a chat store)
        self._question: str | None = None  # the page's id of that question: its answer goes where it was asked
        self._answering_in: str | None = None  # the private chat the answer being thought or said belongs to
        # While a conversation runs: holds the log's scrub on from the moment anything of it is private (listening
        # began in a private chat, or a request was taken into one) until the conversation's last line is logged.
        self._private_holds: ExitStack | None = None

    @property
    def state(self) -> str:
        return self._state

    @state.setter
    def state(self, value: str) -> None:
        self._state = value
        self._publish("state", value)

    def _publish(self, method: str, *args, **kwargs):
        """Tell the interface something; it can never break the voice loop."""
        if self.hub is None:
            return None
        try:
            return getattr(self.hub, method)(*args, **kwargs)
        except Exception:  # noqa: BLE001
            log.exception("interface hub failed")
            return None

    # --- controls (tray and page) ----------------------------------------------
    def set_muted(self, muted: bool) -> None:
        """Mute or unmute the mic. A change (only a change) is announced: the `controls` event and the listeners."""
        muted = bool(muted)
        with self._controls_lock:
            if muted == self._muted:
                return
            self._muted = muted
            log.info("mic %s", "muted" if muted else "unmuted")
            self._controls_changed()  # under the lock: two quick changes are announced in the order made

    def add_controls_listener(self, callback: Callable[[], None]) -> None:
        """`callback()` runs after every change of muted or paused, on the changing thread, with the controls lock
        held: it must be quick and must not call set_muted or set_paused."""
        self._controls_listeners.append(callback)

    def _controls_changed(self) -> None:
        self._publish("publish", {"type": "controls", "muted": self._muted, "paused": self._paused})
        for callback in list(self._controls_listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001 - one listener (the tray) must never break the others or the caller
                log.exception("controls listener failed")

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        """Pause (which also cuts off what is being said) or resume. Announced like set_muted."""
        paused = bool(paused)
        with self._controls_lock:
            if paused == self._paused:
                return
            self._paused = paused
            if paused:
                self.stop_event.set()
            log.info("jarvis %s", "paused" if paused else "resumed")
            self._controls_changed()

    def stop_answer(self, private: str | None = None) -> bool:
        """Stop (the page's button): cut short the answer or announcement being thought or said. True if there was
        one. Unlike "Hey Jarvis" it starts nothing new and leaves _turn_id alone, so the turn that is cut off
        restores the music as it ends. It only sets that answer's own event: never mute, pause or the wake word.
        `private`: only if it is an answer given in that private chat."""
        if self.state not in ("thinking", "speaking"):
            return False
        if private is not None and self._answering_in != private:
            return False
        self.stop_event.set()
        return True

    def shutdown(self) -> None:
        self._shutdown.set()
        self.stop_event.set()

    # --- wake word callback (wake thread: must not block) ----------------------
    def on_wake(self) -> None:
        if self._muted or self._paused or self._shutdown.is_set():
            return
        if self.state in ("thinking", "speaking"):
            if self.config.audio_mode != "headset":
                return  # speakers: Jarvis would hear itself
            self._interrupted = True
            self._turn_id += 1  # the turn being cut off leaves the music down for the one that follows
            self.stop_event.set()
            self.wake_event.set()
        elif self.state == "idle":
            self.wake_event.set()

    # --- reminders (reminders thread: must not block) ----------------------------------
    def announce(self, lines: list[str], show: bool = True, chat: str | None = None) -> None:
        """Something is due: show it now, say it at the next quiet moment (never over the user or an answer).
        `show` False: only said (a result for a private chat that has ended is in no chat's log). `chat`: the
        private chat it is for: shown there or nowhere."""
        if not lines:
            return
        if show:
            self._publish("reply", " ".join(lines), [], done=True, unasked=True, **({"chat": chat} if chat else {}))
        with self._due_lock:
            self._due.extend(lines)  # Unnoted lines keep their type through the queue

    def _take_due(self) -> list[str]:
        with self._due_lock:
            lines, self._due = self._due, []
        return lines

    # --- main loop ---------------------------------------------------------------
    def run(self) -> None:
        self.wake.start()
        try:
            while not self._shutdown.is_set():
                if self.wake_event.wait(timeout=0.2):
                    self.wake_event.clear()
                    if not self._shutdown.is_set():
                        self.run_turn()
                elif self._due and not self._paused:
                    self.run_announcement()
        finally:
            self.wake.stop()

    def run_announcement(self) -> None:
        """Say what came due (music down, a tone first), then listen for a reply like after an answer."""
        with ExitStack() as self._private_holds:
            try:
                self._run_announcement()
            finally:
                self._private_holds = None

    def run_turn(self) -> None:
        """One conversation: the request after "Hey Jarvis", then follow-ups while the user keeps talking."""
        with ExitStack() as self._private_holds:
            try:
                self._run_turn()
            finally:
                self._private_holds = None

    def _hold_private(self) -> None:
        """Something of this conversation is private: from now to its end no value of a log line is written."""
        holds = self._private_holds
        if holds is not None and not getattr(holds, "held", False):
            holds.held = True
            holds.enter_context(hold_private())

    def _hearing_in(self) -> str | None:
        """Called as listening starts: the private chat that is open now (None: an ordinary chat). What is heard
        belongs to that chat; if it has ended by the time the words are known, they are dropped, never taken into
        the chat that opened instead."""
        took = getattr(self.chats, "private_id", None)
        private = took() if callable(took) else None
        private = private if isinstance(private, str) else None
        if private is not None:
            self._hold_private()
        return private

    def _run_announcement(self) -> None:
        lines = self._take_due()
        if not lines:
            return
        self._turn_id += 1
        turn_id = self._turn_id
        duck = None
        try:
            if self.spotify is not None:
                duck = threading.Thread(target=self._duck_after, args=(self.restore_thread,),
                                        name="duck", daemon=True)
                duck.start()
            if not self._say_due(lines, wait_for=duck) or self._muted:
                return
            text = self._listen_followup()
            if text:
                self._converse(text)
        except Exception:  # noqa: BLE001 - the loop must survive anything
            log.exception("announcement failed")
        finally:
            if duck is not None:
                self.restore_thread = threading.Thread(target=self._restore_after, args=(duck, turn_id),
                                                       name="restore", daemon=True)
                self.restore_thread.start()
            self.state = "idle"

    def _say_due(self, lines: list[str], wait_for: threading.Thread | None = None) -> bool:
        """Speak due reminders. True if they were said to the end."""
        self.stop_event = stop = threading.Event()  # "Hey Jarvis" cuts it short, like an answer
        noted = [line for line in lines if not isinstance(line, Unnoted)]  # a result for another chat stays out
        if noted:
            self.brain.note_said(" ".join(noted))  # so a reply ("5 more minutes") has something to refer to
        mode = self.config.audio_mode
        self.state = "speaking"
        if mode == "speakers":
            self.wake.set_enabled(False)  # Jarvis would hear itself
        try:
            self.sounds.reminder_tone()
            if wait_for is not None:
                wait_for.join(timeout=1.5)  # let the music go down first (a network call)
            said = bool(self.speaker.speak(lines, stop) and not stop.is_set())
            if not said and self._paused:  # paused mid-way: say it all again once Jarvis is back
                with self._due_lock:
                    self._due[:0] = lines
            return said
        finally:
            if mode == "speakers":
                self.wake.set_enabled(True)

    def _run_turn(self) -> None:
        self._turn_id += 1
        turn_id = self._turn_id
        interrupted, self._interrupted = self._interrupted, False
        self._private_turn = self._asked_in = self._question = None
        self.state = "listening"
        heard_in = self._hearing_in()
        q = self.mic.subscribe()  # first: catch speech that follows the wake word immediately
        duck = None
        try:
            self.sounds.chime()
            if self.spotify is not None:
                # Spotify calls are network round-trips: never make the listener wait for them.
                duck = threading.Thread(target=self._duck_after, args=(self.restore_thread,),
                                        name="duck", daemon=True)
                duck.start()
            text = self._hear(q, self.recorder)
            if not text:
                log.info("nothing heard")
                return
            log.info("request: %s", text)
            if interrupted and is_stop_phrase(text):
                log.info("stopped by voice")  # "Hey Jarvis... stop": just silence, don't pause the music
                return
            if self._new_chat(text, heard_in):
                return
            self._show_question(text)
            self._converse(text)
        except Exception:  # noqa: BLE001 - the loop must survive anything
            log.exception("turn failed")
            self._publish("reply", APOLOGY, [], done=True, **self._shown_in())
            try:
                self.sounds.error_tone()
                self.speaker.speak([APOLOGY], threading.Event())
            except Exception:  # noqa: BLE001
                log.exception("could not even apologise")
        finally:
            if duck is not None:
                self.restore_thread = threading.Thread(target=self._restore_after, args=(duck, turn_id),
                                                       name="restore", daemon=True)
                self.restore_thread.start()
            self.state = "idle"

    def _converse(self, text: str) -> None:
        """Answer, then keep listening for a reply, so a conversation needs no "Hey Jarvis" each time.
        Reminders that came due meanwhile are said between an answer and listening again."""
        while True:
            if not self._answer(text):
                return  # silent music command, interrupted or stopped: nothing to follow up on
            due = self._take_due()
            if due and not self._say_due(due):
                return
            text = self._listen_followup()
            if not text:
                return

    def _listen_followup(self) -> str | None:
        if self._muted:
            return None  # mic muted meanwhile (tray): no listening for a reply
        self.state = "listening"
        heard_in = self._hearing_in()
        q = self.mic.subscribe()
        self.sounds.followup_tone()
        text = self._hear(q, self.followup_recorder)
        if not text:
            log.info("conversation over")
            return None
        if is_end_phrase(text):
            kept = self.brain.drop_pending_removal()  # "no" to Jarvis's "Remove ..., sir?"
            if kept or not _asks_to_cancel(text):
                log.info("conversation ended: %s", text)
                if kept:
                    from jarvis.brain import KEPT_MSG

                    self._say_line(KEPT_MSG)
                return None
            # "Cancel that" with the answer finished is a request like any other: the brain's to carry out
        log.info("follow-up: %s", text)
        if self._new_chat(text, heard_in):
            return None
        self._show_question(text)
        return text

    def _new_chat(self, text: str, heard_in: str | None = None) -> bool:
        """Run what was said past the chat store before it is shown or answered: a new chat after 3 hours of quiet,
        or on "new chat" (True: a new chat is open, the phrase is only said back, and the conversation ends).

        `heard_in`: the private chat that was open when listening began. If it has ended since, what was said is
        dropped (True: Jarvis says so, and the conversation ends)."""
        self._private_turn = self._asked_in = self._question = None
        if self.chats is None:
            return False
        try:
            new = self.chats.before_user(text, **({} if heard_in is None else {"private": heard_in}))
        except LookupError:
            from jarvis.brain import PRIVATE_ENDED_MSG

            log.info("a request for a private chat that has ended was dropped")
            self._say_line(PRIVATE_ENDED_MSG, show=False)
            return True
        if not new:
            # Taken into a private chat: the request stays bound to it (shown and answered there, or not at all)
            took = getattr(self.chats, "asked_in_private", None)
            private = took() if callable(took) else None
            self._private_turn = private if isinstance(private, str) else None
            if self._private_turn is not None:
                self._hold_private()
            else:
                asked_in = getattr(self.chats, "asked_in", None)
                asked_in = asked_in() if callable(asked_in) else None
                self._asked_in = asked_in if isinstance(asked_in, str) else None
            return False
        from jarvis.chats import NEW_CHAT_SAID

        log.info("new chat by voice")
        self._say_line(NEW_CHAT_SAID, show=False)
        return True

    def _shown_in(self) -> dict:
        """For the hub's `reply`: the private chat the request belongs to, or the ordinary question it answers, so
        that no part of the answer is ever shown, or saved, in another chat."""
        if self._private_turn is not None:
            return {"chat": self._private_turn}
        return {} if self._question is None else {"question": self._question}

    def _show_question(self, text: str) -> None:
        """Put the request on the page, in the private chat it was taken into if it was one."""
        private = {} if self._private_turn is None else {"chat": self._private_turn}
        shown_as = self._publish("user", text, "voice", **private)
        self._question = shown_as if self._asked_in is not None else None

    def _say_line(self, line: str, show: bool = True) -> None:
        """Say one short line of Jarvis's own, outside an answer. `show`: put it on the page as a reply too."""
        if show:
            self._publish("reply", line, [], done=True, unasked=True)
        self.state = "speaking"
        mode = self.config.audio_mode  # settings may change meanwhile: undo exactly what was done
        if mode == "speakers":
            self.wake.set_enabled(False)  # Jarvis would hear itself
        try:
            self.speaker.speak([line], threading.Event())
        finally:
            if mode == "speakers":
                self.wake.set_enabled(True)

    def _hear(self, q: queue.Queue, recorder) -> str | None:
        """Record one utterance from `q` (then let go of it) and transcribe it."""
        try:
            audio = recorder(self._frames(q))
        except _MicSilent:
            log.warning("no audio from the microphone for %.1f s: giving up on listening", self.mic_timeout_s)
            return None
        finally:
            self.mic.unsubscribe(q)
        if self._muted or self._paused or self._shutdown.is_set():
            return None  # muted, paused or quitting mid-sentence: what was caught so far is not a request
        return self.transcriber.transcribe(audio) if audio is not None else None

    def _answer(self, text: str) -> bool:
        """Think and speak. True if an answer was spoken to the end (so a follow-up makes sense)."""
        self.stop_event = stop = threading.Event()
        if self._paused or self._shutdown.is_set():
            return False  # paused (or quitting) since the request was heard: no answer, nothing done
        answering = threading.Event()  # set when the answer is over: ends the "stop" listener
        stop_listener = None
        spoke: list[str] = []
        shown_in = self._shown_in()  # where this answer goes: a later request may be another chat's
        self._answering_in = self._private_turn
        reply: list[str | None] = [None]  # the interface's id for this answer, once it has one
        result: dict = {}  # this turn's links / silent text, filled by the brain while it holds its lock
        mode = self.config.audio_mode  # settings may change mid-answer: undo exactly what was done
        self.state = "thinking"
        finished = False  # False if speak() raised: the question was never heard either
        try:
            if mode == "headset":
                # Headphones: the mic can't hear Jarvis, so a plain "stop" can end the answer.
                stop_listener = threading.Thread(target=self._listen_for_stop, args=(stop, answering),
                                                 name="stop-listener", daemon=True)
                stop_listener.start()
            if mode == "speakers":
                self.wake.set_enabled(False)
            bound = ({"private": self._private_turn} if self._private_turn is not None
                     else {"asked_in": self._asked_in} if self._asked_in is not None else {})
            sentences = self._track_speaking(self.brain.respond(text, stop=stop, result=result, **bound), stop)
            completed = self.speaker.speak(self._show_as_said(sentences, spoke, reply, stop, shown_in), stop)
            if not completed:
                log.info("interrupted")
            if not completed or stop.is_set():
                # Cut off ("stop", "Hey Jarvis"): a "Remove ..., sir?" in it was never put to the user, so a
                # later "yes" must not remove anything. Silently: nobody is waiting to hear "Kept it".
                self.brain.drop_pending_removal()
            finished = True
            said = any(not isinstance(s, PageText) for s in spoke)  # a guide shown in silence is no answer heard
            return bool(completed and said and not stop.is_set())
        finally:
            if not finished:
                self.brain.drop_pending_removal()
            answering.set()
            self._answering_in = None
            # The whole answer (or what got said before it was cut off) for the interface, with its links.
            # A silent music command shows what it did instead.
            final = shown(spoke) or result.get("silent_text")
            if final:
                self._publish("reply", final, list(result.get("links") or []), done=True, reply_id=reply[0],
                              **shown_in)
            if stop_listener is not None:
                stop_listener.join(timeout=3)
            if mode == "speakers":
                self.wake.set_enabled(True)

    # --- helpers -------------------------------------------------------------------
    def _show_as_said(self, sentences: Iterator[str], spoke: list[str], reply: list,
                      stop: threading.Event, shown_in: dict | None = None) -> Iterator[str]:
        """Pass sentences on to the speaker, recording them and showing the answer grow in the interface. Once
        `stop` is set, nothing more is recorded or shown: a sentence that arrives after Stop never reopens the
        finished reply, nor opens one. (The brain itself yields nothing new once it sees `stop`.) If nothing had
        gone to the speaker yet, that one sentence still does, unshown: the speaker checks `stop` and drops it."""
        try:
            passed = False  # a sentence has gone on to the speaker
            for s in sentences:
                if stop.is_set():
                    if passed or isinstance(s, PageText):
                        return
                    passed = True
                    yield s  # not recorded, not shown
                    continue
                page = isinstance(s, PageText)  # a guide's body: shown as it is written, never spoken
                passed = passed or not page
                spoke.append(s)
                reply[0] = self._publish("reply", shown(spoke), [], done=False, reply_id=reply[0],
                                         **(shown_in or {})) or reply[0]
                if not page:
                    yield s
        finally:
            close = getattr(sentences, "close", None)
            if close:
                close()

    def _duck_after(self, restore: threading.Thread | None) -> None:
        """Turn the music down, once the last turn's restore (if still on its way) has landed: read
        mid-way, the ducked level would be taken for the user's own volume."""
        if restore is not None:
            restore.join(timeout=15)
        self.spotify.duck(self.config.duck_ratio)

    def _restore_after(self, duck: threading.Thread, turn_id: int) -> None:
        duck.join(timeout=15)
        if turn_id != self._turn_id:
            return  # a newer turn is listening; it keeps the music down and restores it when it ends
        self.spotify.restore()

    def _listen_for_stop(self, stop: threading.Event, answering: threading.Event) -> None:
        q = self.mic.subscribe()
        try:
            while not (stop.is_set() or answering.is_set()):
                audio = self.stop_recorder(self._frames_until(q, stop, answering))
                if audio is None or self._muted or stop.is_set() or answering.is_set():
                    continue
                text = self.transcriber.transcribe(audio)
                if text and is_stop_phrase(text):
                    log.info("stopped by voice: %s", text)
                    stop.set()
        except Exception:  # noqa: BLE001 - never take the answer down with it
            log.exception("stop listener failed")
        finally:
            self.mic.unsubscribe(q)

    def _frames_until(self, q: queue.Queue, *events: threading.Event) -> Iterator[np.ndarray]:
        while not self._shutdown.is_set() and not any(e.is_set() for e in events):
            try:
                frame = q.get(timeout=0.2)
            except queue.Empty:
                continue
            if not self._muted:  # mic muted (tray): the "stop" listener hears nothing
                yield frame

    def _track_speaking(self, sentences: Iterator[str], stop: threading.Event) -> Iterator[str]:
        try:
            for s in sentences:
                if not stop.is_set() and not isinstance(s, PageText):
                    self.state = "speaking"  # an interrupted turn must not overwrite the new turn's state
                yield s
        finally:
            close = getattr(sentences, "close", None)
            if close:
                close()

    def _frames(self, q: queue.Queue) -> Iterator[np.ndarray]:
        last = time.monotonic()  # the recorder counts time in audio received: with none, it would wait for ever
        while not self._shutdown.is_set() and not self._paused and not self._muted:
            try:
                frame = q.get(timeout=min(0.2, self.mic_timeout_s))
            except queue.Empty:
                if time.monotonic() - last >= self.mic_timeout_s:
                    raise _MicSilent from None
                continue
            last = time.monotonic()
            yield frame


def finish_starting(hub, steps: list[tuple[str, Callable[[], None]]], then: Callable[[], None], log_file,
                    tell: Callable[[str], None] | None = None, cancelled: Callable[[], bool] = lambda: False,
                    first: tuple[str, Callable[[], None]] | None = None,
                    last: tuple[str, Callable[[], None]] | None = None) -> bool:
    """Load the speech models one by one (the window is already up), telling every open page what is loading;
    then `then()` (the greeting, the voice loop). A step that fails stops here and says why, on the page and to the
    user (`tell`). Quit meanwhile (`cancelled`): nothing more is loaded or said. True if Jarvis is ready.
    `first` / `last`: (label, run) before / after the steps, without an announcement of their own (the page
    already says what the first step says): waiting for the window and starting the brain, and waiting for it."""
    plan = ([(first, False)] if first else []) + [(step, True) for step in steps] + ([(last, False)] if last else [])
    for (label, load), announce in plan:
        if cancelled():
            return False
        if announce:
            hub.startup(loading=label)
        try:
            load()
        except Exception:  # noqa: BLE001 - said on the page and in a box; the tray still quits
            log.exception("could not load %s", label)
            msg = LOAD_FAILED.format(what=label, log=log_file)
            hub.startup(error=msg)
            if tell is not None:
                tell(msg)
            return False
    if cancelled():
        return False
    hub.startup(ready=True)
    then()
    return True


def run_voice_app(config: Config, minimized: bool = False, tell: Callable[[str], None] | None = None) -> int:
    """Start the interface, tray and window at once; the speech models load meanwhile in a "starting" thread,
    which then greets and starts the voice loop. `tell` says a failed start to the user: the caller's own
    tell_user, because only the module Jarvis was started as (`python -m jarvis`: "__main__", not
    "jarvis.__main__") knows whether there is a console or a message box is needed."""
    from jarvis.__main__ import CONFIG_PATH
    from jarvis.audio.mic import MicStream
    from jarvis.audio.stt import Transcriber
    from jarvis.audio.tts import Speaker
    from jarvis.audio.wake import WakeListener
    from jarvis.projects import Projects

    log.info("starting voice mode")
    # The project store needs no brain: the hub is on the open project's log before any page connects.
    projects = Projects(config.data_dir)
    chats = open_chats(config, projects)
    from jarvis import private

    private.watch(chats.private_open)  # while a private chat is open, the log keeps no value of any line
    hub = open_hub(config, chats)
    hub.startup(loading="speech recognition")  # a page that connects from now on shows the starting screen
    tailnet = prefetch_tailnet_name()  # looked up meanwhile: it takes a moment, and the page does not need it
    transcriber = Transcriber(config.stt_model_for(config.brain_mode), config.stt_device_for(config.brain_mode))
    speaker = Speaker(config.tts_voice, device=config.tts_device, on_level=_level_publisher(hub))
    mic = MicStream(gain=config.mic_gain)
    holder: dict = {}
    wake = WakeListener(mic, config.wake_threshold, on_wake=lambda: holder["a"].on_wake(),
                        extra_dir=config.data_dir / "wakewords")
    # The brain and Spotify are built in the starting thread (below), after the window is up: assistant and
    # interface get them then. Until then a typed question is answered with "still starting".
    assistant = Assistant(config, mic, wake, transcriber, speaker, None, None, hub=hub)
    holder["a"] = assistant
    assistant.chats = chats
    from jarvis import winapi

    push = make_push(config.data_dir)
    # Proof of "Jarvis's own window" (switching a tool on, test runs, the folder): made at each start, kept only
    # in this process and handed to the window alone, in its URL's fragment (never sent to a server, never given
    # to a browser). Spec 12.1.
    pc_token = secrets.token_urlsafe(32)
    address = start_interface(config, CONFIG_PATH, hub, None, None, assistant, speaker, wake, push=push,
                              tailnet=tailnet, projects=projects, pc_token=pc_token, chats=chats)

    worker = threading.Thread(target=assistant.run, name="assistant", daemon=True)
    quitting = threading.Event()  # set on Quit: cuts the greeting short if it is being said
    built: dict = {}  # "brain": once it exists (Quit closes the engine it started)
    window_up = threading.Event()  # the window has reported ready (or there will be none): the heavy work may begin

    def build_brain_and_watch() -> None:
        from jarvis.__main__ import build_brain, build_spotify

        service = getattr(assistant, "service", None)
        # The settings as they are now: the page may have changed the brain mode while the models loaded.
        current = service.config if service is not None else config
        spotify = build_spotify(current)
        brain = build_brain(current, spotify=spotify, start_help_index=True, projects=projects, chats=chats)
        built["brain"] = brain
        if assistant._shutdown.is_set():  # Quit came while it was being built: nothing is left running
            getattr(brain.ollama, "close", lambda: None)()
            return
        assistant.brain, assistant.spotify = brain, spotify
        if service is not None:
            service.attach(brain, spotify, built_with=current)  # a change since is applied there
            watch_games(service)
        # Reminders run whether or not the models load: the page and the phone hear of them at once; what comes
        # due meanwhile waits in the queue and is said right after the greeting, once the voice loop runs.
        notifier = phone_notifier(push, assistant, winapi.idle_seconds) if push is not None else None
        watch_reminders(brain.ctx.reminders, assistant, notifier=notifier)
        announce = sim_announcer(assistant, brain, chats, notifier)  # a finished test: page, speech, phone, chat
        brain.ctx.announce = announce
        if brain.ctx.simulate is not None:
            brain.ctx.simulate.announce = announce
        watch_mornings(config.data_dir / "briefing.json", brain, assistant, winapi.idle_seconds)
        # The chat passes (the record fold, automatic memory) come last: reminders must not wait for them.
        from jarvis.chat_passes import Passes

        passes = Passes(brain, chats, projects=projects, memory=getattr(brain.ctx, "memory", None),
                        remember_on=lambda: (service.config if service is not None else config).auto_memory,
                        on_remembered=service.remembered if service is not None else None)
        chats.add_listener(passes.on_switch)
        built["passes"] = passes
        passes.catch_up()
        passes.start()

    brain_thread: list[threading.Thread] = []
    brain_failure: list[BaseException] = []

    def begin() -> None:
        """Heavy work (the Claude client and the speech models: imports, certificate stores, CUDA) holds the
        interpreter for seconds at a time on a cold start, and would freeze the window while it is created.
        So it waits for the window; a window that never reports (none configured, no pywebview) is not waited for."""
        waited = 0.0
        while not window_up.wait(0.1) and waited < WINDOW_WAIT_S and not assistant._shutdown.is_set():
            waited += 0.1
        if assistant._shutdown.is_set():
            return  # Quit came first: nothing heavy is started, and no local engine

        def run() -> None:
            try:
                build_brain_and_watch()
            except BaseException as e:  # noqa: BLE001 - said by finish_brain, in the place a failed model is said
                log.exception("could not build the brain")
                brain_failure.append(e)
                service = getattr(assistant, "service", None)
                if service is not None:  # typed questions and the page's buttons now say so, not "still starting"
                    service.fail(LOAD_FAILED.format(what="his brain", log=config.data_dir / "logs" / "jarvis.log"))

        brain_thread.append(threading.Thread(target=run, name="brain", daemon=True))
        brain_thread[0].start()  # while the models load: typed questions are answered as soon as it is done

    def finish_brain() -> None:
        while brain_thread and brain_thread[0].is_alive() and not assistant._shutdown.is_set():
            brain_thread[0].join(0.1)
        if brain_failure:
            raise brain_failure[0]

    def ready() -> None:
        if not (quitting.is_set() or assistant._shutdown.is_set() or assistant.paused):
            try:
                speaker.speak([GREETING], quitting)
            except Exception:  # noqa: BLE001 - no greeting (say no sound device yet) must not leave Jarvis deaf
                log.exception("could not greet")
        if not assistant._shutdown.is_set():
            worker.start()

    def load_listening() -> None:
        """The wake word, then the voice detector (no label of its own: the page shows three steps). The detector
        that fails here is logged and loaded again on the first request, as before; the wake word stops the start."""
        from jarvis.audio import recorder

        wake.load()
        recorder.preload_vad()

    starting = threading.Thread(
        target=finish_starting, name="starting", daemon=True,
        kwargs=dict(hub=hub, steps=[("speech recognition", transcriber.load), ("the voice", speaker.load),
                                    ("the wake word", load_listening)],
                    then=ready, log_file=config.data_dir / "logs" / "jarvis.log", tell=tell,
                    cancelled=assistant._shutdown.is_set, first=("his brain", begin), last=("his brain", finish_brain)))
    starting.start()

    def close_engine() -> None:
        if built.get("passes") is not None:
            built["passes"].stop()
        brain = built.get("brain")
        if brain is not None:
            getattr(brain.ollama, "close", lambda: None)()  # a llama-server Jarvis started ends with him

    def stop_starting() -> None:
        assistant.shutdown()
        quitting.set()
        # A model may still be loading (up to QUIT_WAIT_S more). Meanwhile a new start must find no Jarvis:
        # stop answering and free the port, end the llama-server this one started, then give up the marker.
        if assistant.stop_interface is not None:
            try:
                assistant.stop_interface()
            except Exception:  # noqa: BLE001 - quitting goes on regardless
                log.exception("could not stop the interface")
        close_engine()
        from jarvis import single

        single.release()
        starting.join(timeout=QUIT_WAIT_S)  # a model still loading: wait for it, but never hang on Quit

    try:
        from jarvis.tray import run_tray
    except ImportError:
        run_tray = None
    try:
        local_url = f"http://127.0.0.1:{config.web_port}"
        shown = False
        if not (address and run_tray is not None):
            window_up.set()  # no window will come
        if address and run_tray is not None:
            from jarvis.web.window import open_window_loop

            def start_tray(window) -> None:
                window_up.set()
                assistant.show_ui = window.show  # a second start of Jarvis shows this window
                threading.Thread(target=run_tray, name="tray", daemon=True,
                                 kwargs=dict(assistant=assistant, open_ui=window.show, on_quit=window.quit,
                                             address=address)).start()

            try:
                shown = open_window_loop(f"{local_url}/#pc={pc_token}", config.open_window, start_tray,
                                         minimized=minimized)  # blocks until Quit
            finally:
                window_up.set()
        if not shown:
            if run_tray is None:
                starting.join()  # no tray and no window: only the voice loop keeps Jarvis going
                if worker.ident is not None:
                    worker.join()
            else:
                import webbrowser

                open_ui = (lambda: webbrowser.open(local_url)) if address else None  # never the token
                assistant.show_ui = open_ui
                run_tray(assistant, open_ui=open_ui, address=address)  # blocks until Quit
        stop_starting()
        if worker.ident is not None:
            worker.join(timeout=3)
    except KeyboardInterrupt:
        assistant.shutdown()
        quitting.set()
    finally:
        mic.close()
        close_engine()
        brain = built.get("brain")
        if brain is not None:
            from jarvis.usage import drain

            drain(getattr(brain, "usage", None), USAGE_WAIT_S)
    return 0


SIM_DONE_USER = "(the test finished)"  # the chat's record of why Jarvis spoke: nobody asked


def sim_announcer(assistant: Assistant, brain, chats, notifier) -> Callable[[str, str | None], None]:
    """What a finished simulation does with its sentence: the page now and speech at the next quiet moment, the phone
    (same "away" rule as reminders), the chat the request came from (its file and its conversation, for as long as
    the chat lasts, current or not), and the brain's next question. Each step is guarded: one failing never stops
    the others."""
    def announce(text: str, chat_id: str | None) -> None:
        # Asked for in a private chat that has ended since: the result is said (and sent to the phone, and its
        # report is where reports are), but it is shown in no chat, kept in none, and not handed to the brain.
        gone = private = False
        if chats is not None and chat_id is not None:
            try:
                private = chats.private_id() == chat_id  # asked before `gone`: a chat that ends in between is gone
                gone = chats.private_gone(chat_id) is True
            except Exception:  # noqa: BLE001
                log.exception("asking whether the simulation's chat was a private one failed")
        try:
            # noted below, and only in the chat that asked
            assistant.announce([Unnoted(text)], **({"show": False} if gone else {"chat": chat_id} if private else {}))
        except Exception:  # noqa: BLE001
            log.exception("announcing the simulation result failed")
        if notifier is not None:
            try:
                notifier.notify(text)
            except Exception:  # noqa: BLE001
                log.exception("sending the simulation result to the phone failed")
        if gone:
            return
        in_this_chat = True
        if chats is not None:
            try:
                in_this_chat = chats.current().id == chat_id
            except Exception:  # noqa: BLE001
                log.exception("finding the current chat failed")
        if chats is not None and chat_id is not None:
            try:
                if not chats.add_exchange(chat_id, SIM_DONE_USER, text) and private:
                    return  # the private chat ended a moment ago: nothing more is told of it
            except Exception:  # noqa: BLE001
                log.exception("saving the simulation result in its chat failed")
            else:
                try:
                    # that chat's next turn has it, however late; noted and said in one call, so a turn starting
                    # meanwhile takes both or neither and the model hears it once
                    brain.note_exchange(chat_id, SIM_DONE_USER, text, said=in_this_chat)
                    return
                except Exception:  # noqa: BLE001
                    log.exception("telling the brain about the simulation result's exchange failed")
        if in_this_chat:
            try:
                brain.note_said(text)
            except Exception:  # noqa: BLE001
                log.exception("telling the brain about the simulation result failed")
    return announce


def watch_reminders(reminders, assistant: Assistant, every_s: float = 1.0, notifier=None) -> None:
    """Say timers and reminders as they come due. `notifier` (push.PhoneNotifier) may send them to the phone too:
    after the announcement is handed over, and in the background, so that it never delays the speech."""
    from jarvis.reminders import announcement

    def due(items) -> None:
        assistant.announce(announcement(items, reminders.clock()))
        if notifier is not None:
            notifier.due(items)

    reminders.start(due, every_s=every_s, ready=lambda: not assistant.paused,  # paused: saved until Jarvis is back
                    on_held=notifier.held if notifier is not None else None)  # ...but the phone hears of them


def prefetch_tailnet_name():
    """Start looking up this PC's tailnet name now and return a `lookup` for AllowedHosts: its first call waits for
    that answer, later ones (the minute-by-minute refresh) look it up again."""
    box: dict = {}
    done = threading.Event()

    def look() -> None:
        try:
            from jarvis.web.server import tailscale_dns_name

            box["name"] = tailscale_dns_name()
        except Exception:  # noqa: BLE001 - AllowedHosts asks again itself
            log.debug("tailnet name prefetch failed", exc_info=True)
        finally:
            done.set()

    threading.Thread(target=look, name="tailnet", daemon=True).start()
    first = [True]

    def lookup():
        from jarvis.web.server import tailscale_dns_name

        if first[0]:
            first[0] = False
            done.wait(10)
            if "name" in box:
                return box["name"]
        return tailscale_dns_name()
    return lookup


def make_push(data_dir):
    """The phone-reminder service, or None (and a log line) if it can't start: Jarvis runs without it."""
    try:
        from jarvis.push import PushService

        return PushService(data_dir)
    except Exception:  # noqa: BLE001 - phone reminders are an extra; they must never stop Jarvis starting
        log.exception("phone reminders are off: the push service could not start")
        return None


def phone_notifier(push, assistant: Assistant, idle_seconds):
    """Sends due items to the phone as the phone_reminders setting says (read live: the drawer can change it)."""
    from jarvis.push import PhoneNotifier

    return PhoneNotifier(push, mode=lambda: assistant.config.phone_reminders, idle=idle_seconds,
                         paused=lambda: assistant.paused, muted=lambda: assistant.muted)


def watch_mornings(path, brain, assistant: Assistant, idle_seconds, clock=None, every_s: float = 30.0):
    """Give the morning briefing by itself the first time the user is at the PC in the morning."""
    from jarvis import briefing

    extra = {"clock": clock} if clock is not None else {}
    mornings = briefing.Mornings(path, assistant, idle_seconds=idle_seconds, **extra,
                                 compose_now=lambda: briefing.today(brain.ctx.config, brain.ctx.reminders,
                                                                    calendar=brain.ctx.calendar))
    brain.ctx.mornings = mornings  # "good morning" asked for counts as today's
    mornings.start(every_s)
    return mornings


def watch_games(service, running=None, every_s: float = 10.0):
    """When a game starts, move to Claude (not saved to config.toml) and free the graphics card; go back when it
    closes. Quiet: nothing is said. The owner's own switch during the game ends it."""
    from jarvis import games

    if running is None:
        from jarvis import winapi

        folders = games.GameFolders()
        running = lambda: games.running_titles(winapi.running_programs(), folders.get(),  # noqa: E731
                                               list(service.config.game_processes), folders.programs())
    mode = games.GameMode(running, lambda: service.config.brain_mode,
                          lambda m: service.switch_brain(m, temporary=True),
                          enabled=lambda: service.config.game_mode,
                          hold=lambda: getattr(service, "chats", None) is not None and service.chats.private_open())
    service.on_owner_switch = mode.owner_switched
    if getattr(service, "brain", None) is not None:
        service.brain.playing = mode.playing  # "how do I ..." means in the game that is running
    mode.start(every_s)
    return mode


def open_chats(config: Config, projects):
    """The chat store for this start: the old logs are upgraded, a project left open is closed, and a new empty
    general chat is open (nothing is saved until something is said in it)."""
    from jarvis.chats import Chats
    from jarvis.chats_upgrade import upgrade

    chats = Chats(config.data_dir, projects=projects)
    try:
        upgrade(config.data_dir, chats, projects)
    except Exception:  # noqa: BLE001 - a failed upgrade must not stop Jarvis starting; the old logs stay
        log.exception("could not upgrade the old chat logs")
    try:
        projects.close()  # before any listener exists: every start opens a new general chat with no project open
    except Exception:  # noqa: BLE001
        log.exception("could not close the project left open")
    chats.start_new(None)
    chats.archive_old()
    chats.follow_projects(projects)  # opening a project opens its newest sub-chat; closing it, a new general chat
    return chats


def open_hub(config: Config, chats):
    """The page's hub, on the open chat's log, following every switch."""
    from jarvis.web.hub import Hub, follow_chats

    now = chats.current()
    hub = Hub(chats.history_path(now.id), project=now.project, chat=now.id)
    hub.title_of = lambda chat_id: _title(chats, chat_id)
    follow_chats(hub, chats)
    return hub


def _title(chats, chat_id: str) -> str:
    try:
        return chats.meta(chat_id)["title"]
    except LookupError:
        return ""


def start_interface(config: Config, config_path, hub, brain, spotify, assistant, speaker, wake, push=None,
                    tailnet=None, projects=None, pc_token: str | None = None, chats=None) -> str | None:
    """Start the web interface. Returns the address to show (the tailnet one when known), or None if it
    couldn't start. Never raises: voice Jarvis runs regardless. `brain` None: it is built later and given to
    `assistant.service.attach`. `tailnet`: how to look up the tailnet name (default: ask Tailscale now).
    `projects`: the project store, there before the brain (the project tools come with the brain).
    `pc_token`: the token only Jarvis's own window gets (None: no request is the window)."""
    try:
        from jarvis.web.server import AllowedHosts, create_app, keep_refreshing, start_server
        from jarvis.web.service import JarvisService

        service = JarvisService(hub, brain, spotify, config, config_path, assistant=assistant, speaker=speaker,
                                wake=wake, ollama=getattr(brain, "ollama", None),
                                reminders=getattr(getattr(brain, "ctx", None), "reminders", None),
                                memory=getattr(getattr(brain, "ctx", None), "memory", None),
                                projects=projects if projects is not None
                                else getattr(getattr(brain, "ctx", None), "projects", None),
                                project_tools=getattr(getattr(brain, "ctx", None), "project_tools", None),
                                starting=brain is None, chats=chats)
        assistant.service = service  # for game mode
        if brain is not None:
            brain.on_switch = service.switch_brain  # before the server starts: voice switching works without it
            brain.on_unrestricted = service.switch_unrestricted
        allowed = AllowedHosts(config.web_port, **({"lookup": tailnet} if tailnet is not None else {}))
        if push is not None:  # the VAPID "sub" claim: the tailnet address, once Tailscale is known
            push.sub_source = allowed.address
        web = start_server(create_app(service, hub, allowed, push=push, pc_token=pc_token), config.web_port)
        assistant.stop_interface = web.stop  # Quit stops answering at once (see run_voice_app)
        service.start_polling()
        service.start_private_watch()  # a private chat is erased after its ten minutes without activity
        keep_refreshing(allowed)
        address = allowed.address()
        log.info("interface at %s", address)
        print(f"Jarvis interface: {address}")
        return address
    except Exception:  # noqa: BLE001
        log.exception("interface failed to start; voice still works")
        return None


def _level_publisher(hub, every_s: float = 0.05):
    """Speaking loudness for the reactor, at most 20 updates a second."""
    last = [0.0]

    def publish(level: float) -> None:
        now = time.monotonic()
        if level == 0.0 or now - last[0] >= every_s:
            last[0] = now
            hub.publish({"type": "level", "level": round(level, 2)})
    return publish
