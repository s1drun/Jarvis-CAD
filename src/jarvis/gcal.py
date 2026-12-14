"""The user's Google Calendar, through Google's REST API: list events of every calendar ticked in Google Calendar,
add to and remove from the primary one.

The browser sign-in happens only in `python -m jarvis --setup` (sign_in); voice mode loads the saved token
(connect) and never opens a browser. Removing never emails anyone."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import requests
from google.auth.exceptions import GoogleAuthError, TransportError

try:  # only needed for setup's sign-in
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:  # pragma: no cover
    InstalledAppFlow = None

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.events",
          "https://www.googleapis.com/auth/calendar.calendarlist.readonly"]
API_URL = "https://www.googleapis.com/calendar/v3"
EVENTS_URL = f"{API_URL}/calendars/primary/events"  # adding and removing: the user's own calendar only
CALENDAR_LIST_URL = f"{API_URL}/users/me/calendarList"
MAX_CALENDARS = 15
TIMEOUT_S = 5
MAX_RESULTS = 50
PLACE_MAX = 40
MAX_PAGES = 10  # of MAX_RESULTS each: a full school timetable fits, and a broken answer can't loop for ever
NOT_CONNECTED_MSG = "Your calendar isn't connected yet, sir. Run Jarvis setup."
UNREACHABLE_MSG = "I can't reach your calendar right now, sir."
_UNREADABLE = (AttributeError, KeyError, TypeError, ValueError, OSError, OverflowError)  # what _event raises on an event it can't read


class CalendarError(Exception):
    """Something went wrong; str() is the sentence to say."""


class _Http(CalendarError):
    """Google answered with this error status."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


class _Gone(_Http):
    """Google answered 404 or 410: what was asked for isn't there (any more)."""


class _Forbidden(_Http):
    """Google answered 403 (or the sign-in refresh failed over a scope): str() is still "not connected"."""


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    start: datetime  # local, offset-aware; an all-day event starts at local midnight
    end: datetime
    all_day: bool
    shared: bool  # has other people on it, or someone else organised it: Jarvis never removes these
    own: bool = True  # in the user's primary calendar; only these are ever removed
    location: str = ""  # where it is, short enough to say: up to the first comma, at most PLACE_MAX characters


class GoogleCalendar:
    def __init__(self, session):
        self.session = session  # google.auth.transport.requests.AuthorizedSession, or a fake in tests
        self._primary_only = False  # the saved sign-in lacks the calendarList scope: told once, then not asked again

    def events(self, start: datetime, end: datetime) -> list[Event]:
        """Events of every calendar ticked in Google Calendar, merged and sorted by start."""
        calendars = self._calendars()
        events: list[Event] = []
        for cal_id, own in calendars:
            try:
                events += self._calendar_events(cal_id, own, start, end)
            except _Http as e:
                if own:
                    raise
                log.warning("one of your calendars is left out, it answered %s", e.status)
        events.sort(key=lambda e: e.start)
        return events

    def _calendars(self) -> list[tuple[str, bool]]:
        """(id, own) of the calendars to read; just the primary one if the sign-in can't list them."""
        if self._primary_only:
            return [("primary", True)]
        try:
            body = self._call("GET", CALENDAR_LIST_URL, params={"maxResults": 250})
        except _Forbidden:
            return self._fall_back()
        entries = body.get("items")
        if not isinstance(entries, list):
            log.warning("calendar answered something that isn't a list of calendars")
            raise CalendarError(UNREACHABLE_MSG)
        picked = [e for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)
                  and e.get("selected") is True and not e.get("deleted") and not e.get("hidden")]
        picked.sort(key=lambda e: e.get("primary") is not True)  # the user's own first, so the cap never drops it
        if len(picked) > MAX_CALENDARS:
            log.warning("more than %s calendars ticked: the rest are left out", MAX_CALENDARS)
        return [(e["id"], e.get("primary") is True) for e in picked[:MAX_CALENDARS]]

    def _fall_back(self) -> list[tuple[str, bool]]:
        log.warning("calendar can't list your calendars with this sign-in: run Jarvis setup again to see the "
                    "other calendars; reading only your own")
        self._primary_only = True
        return [("primary", True)]

    def _calendar_events(self, cal_id: str, own: bool, start: datetime, end: datetime) -> list[Event]:
        url = f"{API_URL}/calendars/{quote(cal_id, safe='')}/events"
        params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                  "orderBy": "startTime", "maxResults": MAX_RESULTS}
        items: list[dict] = []
        for _ in range(MAX_PAGES):
            body = self._call("GET", url, params=params)
            page = body.get("items") or []
            if not isinstance(page, list):
                log.warning("calendar answered something that isn't a list of events")
                raise CalendarError(UNREACHABLE_MSG)
            items += page
            token = body.get("nextPageToken")  # Google may send a short or even empty page with more to come
            if not token:
                break
            params = {**params, "pageToken": token}
        else:
            log.warning("calendar has more than %s pages of events: the rest are left out", MAX_PAGES)
        events = []
        for raw in items:
            try:
                if raw.get("status") != "cancelled":
                    events.append(_event(raw, own))
            except _UNREADABLE as e:  # one odd event must not cost the whole list (and with it the briefing)
                log.warning("calendar event left out, it can't be read: %s", type(e).__name__)
        return events

    def add(self, title: str, start: datetime, end: datetime, all_day: bool) -> Event:
        if all_day:
            when = {"start": {"date": start.date().isoformat()}, "end": {"date": end.date().isoformat()}}
        else:
            when = {"start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}}
        raw = self._call("POST", EVENTS_URL, json={"summary": title, **when})
        try:
            return _event(raw)
        except _UNREADABLE as e:
            log.warning("calendar answered an add with something that isn't an event: %s", type(e).__name__)
            raise CalendarError(UNREACHABLE_MSG) from None

    def delete(self, event_id: str) -> bool:
        """True if this removed it; False if it was already gone (removed somewhere else since it was listed)."""
        try:
            self._call("DELETE", f"{EVENTS_URL}/{event_id}", params={"sendUpdates": "none"})
        except _Gone:
            return False
        return True

    def _call(self, method: str, url: str, params: dict | None = None, json: dict | None = None) -> dict:
        try:
            r = self.session.request(method, url, params=params, json=json, timeout=TIMEOUT_S)
        except TransportError as e:  # offline while refreshing the sign-in: not a refused sign-in
            log.warning("calendar unreachable: %s", type(e).__name__)
            raise CalendarError(UNREACHABLE_MSG) from None
        except GoogleAuthError as e:
            log.warning("calendar sign-in refused: %s", type(e).__name__)
            if "scope" in str(e).lower():  # a saved sign-in from before a new scope was asked for
                raise _Forbidden(NOT_CONNECTED_MSG, 403) from None
            raise CalendarError(NOT_CONNECTED_MSG) from None
        except requests.RequestException as e:
            log.warning("calendar unreachable: %s", type(e).__name__)
            raise CalendarError(UNREACHABLE_MSG) from None
        if r.status_code in (401, 403):
            log.warning("calendar refused the sign-in (%s)", r.status_code)
            if r.status_code == 403:
                raise _Forbidden(NOT_CONNECTED_MSG, 403)
            raise CalendarError(NOT_CONNECTED_MSG)
        if r.status_code >= 400:
            log.warning("calendar answered %s", r.status_code)
            raise (_Gone if r.status_code in (404, 410) else _Http)(UNREACHABLE_MSG, r.status_code)
        if r.status_code == 204:
            return {}
        try:
            body = r.json()
        except ValueError:  # requests' JSONDecodeError is one: a web page answered (a sign-in wall, a proxy)
            body = None
        if not isinstance(body, dict):
            log.warning("calendar answered something that isn't its JSON")
            raise CalendarError(UNREACHABLE_MSG)
        return body


def _when(value: dict) -> tuple[datetime, bool]:
    if value.get("dateTime"):
        return datetime.fromisoformat(value["dateTime"]).astimezone(), False
    return datetime.combine(date.fromisoformat(value["date"]), datetime.min.time()).astimezone(), True


def _event(raw: dict, own: bool = True) -> Event:
    start, all_day = _when(raw.get("start") or {})
    end = _when(raw["end"])[0] if raw.get("end") else start + (timedelta(days=1) if all_day else timedelta(hours=1))
    others = any(not a.get("self") for a in raw.get("attendees") or [])
    organizer = raw.get("organizer")
    return Event(id=raw["id"], title=(raw.get("summary") or "").strip() or "untitled event", start=start, end=end,
                 all_day=all_day, shared=others or (organizer is not None and organizer.get("self") is not True), own=own,
                 location=_place(raw.get("location")))


def _place(value) -> str:
    """Google's location for speech: only up to the first comma (an address goes on for ever), cut at a word if
    that is still too long."""
    if not isinstance(value, str):
        return ""
    place = value.split(",")[0].strip()
    if len(place) > PLACE_MAX:
        place = place[:PLACE_MAX]
        place = (place.rsplit(" ", 1)[0] if " " in place else place).strip()
    return place


def _client_config() -> dict | None:
    client_id, secret = os.environ.get("GOOGLE_CLIENT_ID"), os.environ.get("GOOGLE_CLIENT_SECRET")
    if not (client_id and secret):
        return None
    return {"installed": {"client_id": client_id, "client_secret": secret,
                          "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                          "token_uri": "https://oauth2.googleapis.com/token",
                          "redirect_uris": ["http://localhost"]}}


def configured() -> bool:
    return _client_config() is not None


def sign_in(token_path: Path) -> str:
    """Setup only: opens the browser for Google's sign-in and keeps the token in `token_path`."""
    flow = InstalledAppFlow.from_client_config(_client_config(), SCOPES)
    creds = flow.run_local_server(port=0, open_browser=True)
    Path(token_path).parent.mkdir(parents=True, exist_ok=True)
    Path(token_path).write_text(creds.to_json(), encoding="utf-8")
    return "Google Calendar connected."


def connect(token_path: Path) -> GoogleCalendar | None:
    """The calendar with the token from setup, or None (not set up). Never opens a browser."""
    if not configured() or not Path(token_path).exists():
        return None
    try:
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2.credentials import Credentials
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    except Exception as e:  # noqa: BLE001 - a broken token file means "not set up", not a crash
        log.warning("Google token unreadable: %s", type(e).__name__)
        return None
    return GoogleCalendar(AuthorizedSession(creds))
