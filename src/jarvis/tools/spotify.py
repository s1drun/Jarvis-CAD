"""Spotify control through the official Web API (needs Spotify Premium)."""

from __future__ import annotations

import logging
import os
import random
import re
import threading
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import requests
import spotipy
from spotipy.exceptions import SpotifyException
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

log = logging.getLogger(__name__)

NO_DEVICE_MSG = "Spotify isn't open on any device, sir."
SIGN_IN_MSG = "I couldn't sign in to Spotify, sir. Jarvis setup may need running again."
SCOPES = ("user-read-playback-state user-modify-playback-state user-library-read "
          "playlist-read-private playlist-read-collaborative")
REDIRECT_URI = "http://127.0.0.1:8888/callback"
VOLUME_STEP = 15


class _NoDevice(Exception):
    pass


class _Miss(Exception):
    """A request that ran but didn't do what was asked (e.g. nothing found). The message is spoken."""


class _Unknown:
    """What now_playing_info() returns when it could not find out (as opposed to None: nothing is playing)."""

    def __repr__(self) -> str:
        return "UNKNOWN"

    def __bool__(self) -> bool:
        return False


UNKNOWN = _Unknown()

STALE_VOLUME_S = 10  # Spotify keeps reporting the previous volume for a moment after a change
RESTORE_TRIES = 3  # turns in a row a failed volume restore is asked again before the old volume is let go


def _no_prompt(*_args, **_kwargs):
    """Stands in for spotipy's sign-in while Jarvis runs: that one asks at the console and waits for ever."""
    raise SpotifyOauthError("no usable Spotify login", error="login_required")


def make_auth(cache_path: Path, open_browser: bool = False) -> SpotifyOAuth:
    Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
    # spotipy's own env names are SPOTIPY_*; Jarvis documents SPOTIFY_*, so pass them explicitly.
    # The timeout is the API client's: the token is refreshed inside its calls, and must not hang one.
    auth = SpotifyOAuth(client_id=os.environ.get("SPOTIFY_CLIENT_ID") or None,
                        client_secret=os.environ.get("SPOTIFY_CLIENT_SECRET") or None,
                        scope=SCOPES, redirect_uri=REDIRECT_URI, cache_path=str(cache_path),
                        open_browser=open_browser, requests_timeout=5)
    if not open_browser:
        # Only setup signs in. Without a usable token (file gone, unreadable) a call now fails like any other.
        auth.get_auth_response = _no_prompt
    return auth


def make_spotify(cache_path: Path, open_browser: bool = False) -> spotipy.Spotify:
    """Spotify client using SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET from the environment.

    open_browser=True only during setup: in voice mode a login page must never pop up over a game."""
    auth = make_auth(cache_path, open_browser=open_browser)
    return spotipy.Spotify(auth_manager=auth, requests_timeout=5, retries=1)


_NAME_FILLER = {"my", "the", "playlist", "called", "named"}
PLAYLIST_MATCH_CUTOFF = 0.6


def _squash(name: str) -> str:
    """'My Rock and Roll playlist' -> 'rockandroll': speech recognition splits and joins words freely.

    Letters of any script count, without their accents ('Töö' -> 'too'): the speech model writes English."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    return "".join(w for w in re.findall(r"[^\W_]+", plain) if w not in _NAME_FILLER)


def _name_score(heard: str, name: str) -> float:
    """How well a heard playlist name fits a real one: 1.0 is the name itself, under the cutoff is not it."""
    said = heard.strip().casefold()
    if said and said == name.strip().casefold():
        return 1.0
    h, n = _squash(heard), _squash(name)
    if not h or not n:
        return 0.0
    if h == n:
        return 0.99
    close = SequenceMatcher(None, h, n).ratio()
    if h in n:  # only part of the name was said ("chill" for Chill Evenings): the more of it, the closer
        close = max(close, PLAYLIST_MATCH_CUTOFF + 0.3 * len(h) / len(n))
    return min(close, 0.98)


_DEVICE_FILLER = {"my", "the", "a", "on", "to", "device"}
_DEVICE_KINDS = {"phone": "Smartphone", "smartphone": "Smartphone", "mobile": "Smartphone",
                 "pc": "Computer", "computer": "Computer", "laptop": "Computer", "desktop": "Computer",
                 "tv": "TV", "television": "TV", "speaker": "Speaker"}


def _device_words(heard: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", heard.casefold()) if not unicodedata.combining(c))
    return [w for w in re.findall(r"[^\W_]+", plain) if w not in _DEVICE_FILLER]


def _match_devices(heard: str, devices: list[dict]) -> list[dict]:
    """The devices a spoken name means, best kind of match first: its exact name, a name containing the words,
    then the kind of device ("phone", "tv"). More than one back means it can't tell."""
    words = _device_words(heard)
    said = "".join(words)
    if not said:
        return []
    named = [(d, "".join(_device_words(str(d.get("name") or "")))) for d in devices]
    for found in ([d for d, n in named if n == said],
                  [d for d, n in named if said in n],
                  [d for d in devices if d.get("type") in {_DEVICE_KINDS[w] for w in words if w in _DEVICE_KINDS}]):
        if found:
            return found
    return []


def _device_name(d: dict) -> str:
    return str(d.get("name") or d.get("type") or "an unnamed device")


def _say_list(names: list[str], joiner: str = "and") -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {joiner} {names[-1]}"


def _artists(item: dict) -> str:
    return ", ".join(a["name"] for a in item.get("artists", []) if a.get("name"))


LIKED_SONGS_URL = "https://open.spotify.com/collection/tracks"


def _link(item: dict, title: str) -> dict | None:
    """A Spotify web link for an item, for the interface (never spoken)."""
    url = (item.get("external_urls") or {}).get("spotify")
    if not url and str(item.get("uri", "")).count(":") == 2:
        _, kind, ident = item["uri"].split(":")
        url = f"https://open.spotify.com/{kind}/{ident}"
    return {"title": title, "url": url, "kind": "spotify"} if url else None


def _dropped_connection(e: Exception) -> bool:
    """A connection that was dropped or refused (requests wraps http.client.RemoteDisconnected in a
    requests ConnectionError; a bare one is a builtin ConnectionError). A timeout is not one."""
    if isinstance(e, requests.exceptions.Timeout):
        return False
    return isinstance(e, (requests.exceptions.ConnectionError, ConnectionError))


class SpotifyController:
    def __init__(self, sp: spotipy.Spotify):
        self.sp = sp
        # One re-entrant lock for the state below (_ducked_from, _restored, _restore_failures, last_*, _chosen).
        # Commands, duck and restore hold it for their whole run, so a duck/restore pair never interleaves with
        # a command. The now-playing poll does NOT hold it across its network call: it only takes it for a
        # moment to read _ducked_from, so a slow poll can never hold up ducking the music.
        self._lock = threading.RLock()
        self._ducked_from: tuple[str | None, int] | None = None
        self._restored: tuple[str | None, int, float] | None = None
        self._restore_failures = 0  # restores in a row that Spotify didn't take
        self.last_ok = False  # did the last tool call do what was asked? (silent success in brain)
        self.last_link: dict | None = None  # web link to what the last call played (interface)
        self.last_moved = False  # did the last call move playback to another device?
        self._chosen: str | None = None  # id of the device the user moved playback to this session

    # --- helpers -------------------------------------------------------
    def _device(self) -> dict:
        devices = (self.sp.devices() or {}).get("devices", [])
        for d in devices:
            if self._chosen and d.get("id") == self._chosen:
                return d
        for d in devices:
            if d.get("is_active"):
                return d
        for d in devices:
            if d.get("type") == "Computer":
                return d
        if devices:  # never start on some device the user didn't pick
            names = _say_list([_device_name(d) for d in devices], "or")
            raise _Miss(f"Spotify isn't open on the PC, sir. I can play on {names}"
                        + (": say which." if len(devices) > 1 else "."))
        raise _NoDevice

    def _safe(self, fn, restricted: str = "Spotify won't allow that right now") -> str:
        """Run a Spotify call; any failure becomes a sentence fit to be spoken (never a URL)."""
        with self._lock:
            return self._safe_locked(fn, restricted)

    def _safe_locked(self, fn, restricted: str) -> str:
        self.last_ok = False
        self.last_link = None
        self.last_moved = False
        try:
            result = fn()
            self.last_ok = True
            return result
        except _Miss as e:
            return str(e)
        except _NoDevice:
            return NO_DEVICE_MSG
        except SpotifyException as e:
            log.warning("spotify error: %s", e)
            if "restriction violated" in str(e).lower():  # e.g. pausing what is already paused
                return restricted
            reason = str(getattr(e, "msg", "") or "").splitlines()[-1:]  # spotipy puts "<url>:" on line 1
            return f"Spotify said no: {reason[0].strip()}" if reason else "Spotify returned an error"
        except SpotifyOauthError as e:  # the token refresh inside the call failed, or there is no login to use
            log.warning("spotify sign-in error: %s", str(e)[:200])  # the text can be a whole HTML error page
            return SIGN_IN_MSG
        except requests.RequestException as e:
            log.warning("spotify network error: %s", e)
            return "I couldn't reach Spotify, sir."
        except Exception:  # noqa: BLE001 - whatever else a call throws, the user hears a sentence
            log.exception("spotify call failed")
            return "Spotify returned an error"

    # --- tools ---------------------------------------------------------
    def play(self, query: str, kind: str | None = None) -> str:
        def run():
            types = kind or "track,artist,album,playlist"
            res = self.sp.search(q=query, type=types, limit=1) or {}

            def first(key):
                items = [i for i in (res.get(key) or {}).get("items", []) if i]
                return items[0] if items else None

            artist, track, album, playlist = first("artists"), first("tracks"), first("albums"), first("playlists")
            if kind is None:
                pick = None
                if artist and artist["name"].casefold() == query.strip().casefold():
                    pick = ("artist", artist)
                elif track:
                    pick = ("track", track)
                elif artist:
                    pick = ("artist", artist)
                elif album:
                    pick = ("album", album)
                elif playlist:
                    pick = ("playlist", playlist)
            else:
                found = {"artist": artist, "track": track, "album": album, "playlist": playlist}.get(kind)
                pick = (kind, found) if found else None
            if not pick:
                raise _Miss(f"I couldn't find {query} on Spotify.")

            what, item = pick
            device = self._device()
            if what == "track":
                self.sp.start_playback(device_id=device["id"], uris=[item["uri"]])
                self.last_link = _link(item, f"{item['name']} by {_artists(item)}")
                return f"Playing {item['name']} by {_artists(item)}"
            self.sp.start_playback(device_id=device["id"], context_uri=item["uri"])
            by = f" by {_artists(item)}" if what == "album" else ""
            self.last_link = _link(item, f"{item['name']}{by}")
            return f"Playing the {what} {item['name']}{by}"

        return self._safe(run)

    def play_playlist(self, name: str) -> str:
        """Play one of the user's own (or followed) playlists, matching the spoken name loosely."""
        def run():
            playlists, page = [], self.sp.current_user_playlists(limit=50)
            while page:
                playlists += [p for p in page.get("items", []) if p and p.get("name")]
                page = self.sp.next(page) if page.get("next") else None
            if not playlists:
                raise _Miss("You don't have any playlists on Spotify")
            best = max(playlists, key=lambda p: _name_score(name, p["name"]))
            if _name_score(name, best["name"]) < PLAYLIST_MATCH_CUTOFF:
                names = ", ".join(p["name"] for p in playlists[:40])
                raise _Miss(f"I couldn't find a playlist called {name}. The user's playlists are: {names}")
            device = self._device()
            self.sp.start_playback(device_id=device["id"], context_uri=best["uri"])
            self.last_link = _link(best, best["name"])
            return f"Playing your playlist {best['name']}"

        return self._safe(run)

    def play_liked(self) -> str:
        def run():
            items = (self.sp.current_user_saved_tracks(limit=50) or {}).get("items", [])
            uris = [i["track"]["uri"] for i in items if i.get("track")]
            if not uris:
                raise _Miss("You don't have any liked songs yet.")
            random.shuffle(uris)
            device = self._device()
            self.sp.start_playback(device_id=device["id"], uris=uris)
            self.last_link = {"title": "Liked Songs", "url": LIKED_SONGS_URL, "kind": "spotify"}
            return f"Playing {len(uris)} of your liked songs on shuffle"

        return self._safe(run)

    def pause(self) -> str:
        return self._safe(lambda: (self.sp.pause_playback(device_id=self._device()["id"]), "Paused")[1],
                          restricted="It's already paused")

    def resume(self) -> str:
        return self._safe(lambda: (self.sp.start_playback(device_id=self._device()["id"]), "Resumed")[1],
                          restricted="It's already playing")

    def next(self) -> str:
        return self._safe(lambda: (self.sp.next_track(device_id=self._device()["id"]), "Skipped to the next track")[1])

    def previous(self) -> str:
        return self._safe(
            lambda: (self.sp.previous_track(device_id=self._device()["id"]), "Back to the previous track")[1]
        )

    def volume(self, level: int | None = None, step: str | None = None) -> str:
        def run():
            device = self._device()
            current = device.get("volume_percent")
            if self._ducked_from is not None:
                current = self._ducked_from[1]  # Jarvis is ducking: work from the real volume
            if current is None:
                current = 50
            if level is not None:
                new = level
            elif step == "up":
                new = current + VOLUME_STEP
            elif step == "down":
                new = current - VOLUME_STEP
            else:
                return f"Volume is at {current} percent"
            new = max(0, min(100, int(new)))
            if self._ducked_from is not None:
                # Takes effect when Jarvis stops talking and restores the volume.
                self._ducked_from = (self._ducked_from[0] or device["id"], new)
            else:
                self.sp.volume(new, device_id=device["id"])
            return f"Volume set to {new} percent"

        return self._safe(run)

    def device(self, name: str | None = None) -> str:
        """No name: say which devices Spotify sees. A name: move playback there, keeping it playing or paused."""
        def run():
            devices = [d for d in (self.sp.devices() or {}).get("devices", []) if d.get("id")]
            if not devices:
                raise _NoDevice
            if not name:
                names = [_device_name(d) + (" (playing now)" if d.get("is_active") else "") for d in devices]
                return f"Spotify can play on {_say_list(names)}, sir."
            found = _match_devices(name, devices)
            if not found:
                raise _Miss("I can't find a device like that, sir. Spotify can play on "
                            f"{_say_list([_device_name(d) for d in devices])}.")
            if len(found) > 1:
                raise _Miss(f"Which one, sir: {_say_list([_device_name(d) for d in found], 'or')}?")
            target = found[0]
            if target.get("is_active"):
                self._chosen = target["id"]
                return f"Spotify is already playing on {_device_name(target)}, sir."
            playing = (self.sp.current_playback() or {}).get("is_playing") is True
            self.sp.transfer_playback(target["id"], force_play=playing)
            self._chosen = target["id"]
            self.last_moved = True
            return f"Moved to {_device_name(target)}, sir."

        result = self._safe(run)
        if not self.last_moved:
            self.last_ok = self.last_ok and not name  # only a listing or a move did what was asked
        return result

    def now_playing(self) -> str:
        def run():
            pb = self.sp.current_playback()
            if not pb or not pb.get("item"):
                return "Nothing is playing right now"
            item = pb["item"]
            state = "Now playing" if pb.get("is_playing") else "Paused on"
            return f"{state}: {item['name']} by {_artists(item)}"

        return self._safe(run)

    def now_playing_info(self) -> dict | None | _Unknown:
        """What's playing, for the interface's Spotify bar. None: nothing is playing. UNKNOWN: could not find
        out (any error, after one retry of a dropped connection): the caller should keep what it shows.

        The network call runs outside the lock, so a slow poll never holds up duck()."""
        with self._lock:
            ducked_before = self._ducked_from
        try:
            pb = self._current_playback_retrying()
            if not pb or not pb.get("item"):
                return None
            item = pb["item"]
            images = sorted((item.get("album") or {}).get("images") or [], key=lambda i: i.get("width") or 0)
            art = next((i["url"] for i in images if (i.get("width") or 0) >= 64), None)
            volume = (pb.get("device") or {}).get("volume_percent")
            with self._lock:
                ducked = self._ducked_from or ducked_before  # ducked now, or was when the question went out
            if ducked is not None:
                volume = ducked[1]  # show the user's volume, not Jarvis's ducked one
            return {"title": item.get("name"), "artist": _artists(item), "album_art": art,
                    "url": (item.get("external_urls") or {}).get("spotify"),
                    "is_playing": bool(pb.get("is_playing")), "volume": volume}
        except Exception as e:  # noqa: BLE001 - the bar keeps what it shows
            log.info("now playing unavailable: %s", e)
            return UNKNOWN

    def _current_playback_retrying(self):
        """current_playback(), asked once more at once if the connection was dropped or refused (Spotify's
        servers close an idle connection about once an hour). Auth errors, rate limits and timeouts are not
        retried: asking again would not help, or would only make a slow answer slower."""
        try:
            return self.sp.current_playback()
        except Exception as e:  # noqa: BLE001
            if not _dropped_connection(e):
                raise
            log.info("now playing: connection dropped (%s), asking once more", e)
            return self.sp.current_playback()

    # --- ducking (never raises) ------------------------------------------
    def duck(self, ratio: float) -> None:
        with self._lock:
            self._duck_locked(ratio)

    def _duck_locked(self, ratio: float) -> None:
        if self._ducked_from is not None:
            return  # already ducked (a new turn interrupted the last, or its restore failed): keep the real volume
        try:
            pb = self.sp.current_playback()
            if not pb or not pb.get("is_playing"):
                return
            device = pb.get("device") or {}
            vol = device.get("volume_percent")
            if vol is None:
                return
            if (self._restored and self._restored[0] == device.get("id")
                    and time.monotonic() - self._restored[2] < STALE_VOLUME_S):
                vol = self._restored[1]  # Spotify may still report the ducked volume we just undid
            self._ducked_from = (device.get("id"), vol)
            self.sp.volume(int(vol * ratio), device_id=device.get("id"))
        except Exception as e:  # noqa: BLE001 - ducking must never break a request
            log.warning("duck failed: %s", e)

    def restore(self) -> None:
        with self._lock:
            self._restore_locked()

    def _restore_locked(self) -> None:
        if self._ducked_from is None:
            return
        device_id, vol = self._ducked_from
        try:
            self.sp.volume(vol, device_id=device_id)
            self._restored = (device_id, vol, time.monotonic())
        except Exception as e:  # noqa: BLE001
            status = getattr(e, "http_status", None)
            refused = (isinstance(e, SpotifyException) and isinstance(status, int)
                       and 400 <= status < 500 and status != 429)
            self._restore_failures += 1
            if not refused and self._restore_failures < RESTORE_TRIES:
                # A timeout or a 5xx. Keep the real volume: the next turn leaves the music as it is and its
                # restore asks again. Forgetting it here would make the ducked volume "the user's" for good.
                log.warning("restore failed, will try again after the next turn: %s", e)
                return
            # Spotify refused (the device is gone or takes no volume), or it fails turn after turn: let go,
            # or ducking and volume changes would wait on this device for ever.
            log.warning("restore failed, music may stay quiet: %s", e)
        self._restore_failures = 0
        self._ducked_from = None
