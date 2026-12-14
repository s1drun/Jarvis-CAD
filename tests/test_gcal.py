from datetime import datetime, timedelta, timezone

import pytest
import requests
from google.auth.exceptions import RefreshError, TransportError

from jarvis import gcal
from jarvis.gcal import CalendarError, GoogleCalendar

TZ = timezone(timedelta(hours=2))
START = datetime(2026, 12, 7, 0, 0, tzinfo=TZ)
END = START + timedelta(days=1)
LIST_URL = "https://www.googleapis.com/calendar/v3/users/me/calendarList"


class Call:
    def __init__(self, method, url, params, json):
        self.method, self.url, self.params, self.json = method, url, params or {}, json


class Response:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        if isinstance(self._body, Exception):  # a body that isn't JSON at all
            raise self._body
        return self._body


class FakeSession:
    def __init__(self, status=200, body=None, raises=None):
        self.status, self.body, self.raises = status, body, raises
        self.calls = []

    def request(self, method, url, params=None, json=None, timeout=None):
        assert timeout is not None, "every Google call needs a timeout"
        if url == LIST_URL:  # an old sign-in without the calendarList scope: these tests are about the primary one
            return Response(403)
        self.calls.append(Call(method, url, params, json))
        if self.raises is not None:
            raise self.raises
        return Response(self.status, self.body)


def item(**kw):
    base = {"id": "e1", "summary": "presentation", "start": {"dateTime": "2026-12-07T18:00:00+02:00"},
            "end": {"dateTime": "2026-12-07T19:00:00+02:00"}, "organizer": {"self": True}}
    base.update(kw)
    return base


def test_events_asks_for_single_occurrences_in_order():
    s = FakeSession(body={"items": []})
    GoogleCalendar(s).events(START, END)
    call = s.calls[0]
    assert call.method == "GET" and call.url.endswith("/calendars/primary/events")
    assert call.params["singleEvents"] == "true" and call.params["orderBy"] == "startTime"
    assert call.params["timeMin"] == START.isoformat() and call.params["timeMax"] == END.isoformat()


def test_an_event_reads_its_title_and_times():
    (e,) = GoogleCalendar(FakeSession(body={"items": [item()]})).events(START, END)
    assert e.id == "e1" and e.title == "presentation" and not e.all_day
    assert e.start == datetime(2026, 12, 7, 18, 0, tzinfo=TZ) and e.end - e.start == timedelta(hours=1)
    assert e.start.tzinfo is not None


def test_an_event_of_your_own_is_not_shared():
    (e,) = GoogleCalendar(FakeSession(body={"items": [item(attendees=[{"email": "x", "self": True}])]})).events(
        START, END)
    assert not e.shared


@pytest.mark.parametrize("extra", [{"attendees": [{"email": "me", "self": True}, {"email": "friend"}]},
                                   {"organizer": {"email": "boss"}}])
def test_an_event_with_others_is_shared(extra):
    (e,) = GoogleCalendar(FakeSession(body={"items": [item(**extra)]})).events(START, END)
    assert e.shared


def test_all_day_event_reads_as_all_day():
    (e,) = GoogleCalendar(FakeSession(body={"items": [
        item(start={"date": "2026-12-11"}, end={"date": "2026-12-12"})]})).events(START, END)
    assert e.all_day and e.start.date().isoformat() == "2026-12-11" and e.start.hour == 0


def test_an_event_without_a_title_gets_one():
    (e,) = GoogleCalendar(FakeSession(body={"items": [item(summary=None)]})).events(START, END)
    assert e.title == "untitled event"


class PagedSession(FakeSession):
    """Google's paging: `pages` maps the pageToken sent (None on the first call) to the body answered."""

    def __init__(self, pages):
        super().__init__()
        self.pages = pages

    def request(self, method, url, params=None, json=None, timeout=None):
        if super().request(method, url, dict(params or {}), json, timeout).status_code == 403:
            return Response(403)
        return Response(200, self.pages[(params or {}).get("pageToken")])


def test_events_past_the_first_page_are_found():
    first = [item(id=f"e{i}") for i in range(50)]
    s = PagedSession({None: {"items": first, "nextPageToken": "t"}, "t": {"items": [item(id="late")]}})
    events = GoogleCalendar(s).events(START, END)
    assert [e.id for e in events] == [f"e{i}" for i in range(50)] + ["late"]
    assert len(s.calls) == 2 and "pageToken" not in s.calls[0].params
    assert s.calls[1].params["pageToken"] == "t" and s.calls[1].params["timeMin"] == START.isoformat()


def test_an_empty_page_with_a_next_page_is_followed():
    s = PagedSession({None: {"items": [], "nextPageToken": "more"}, "more": {"items": [item(id="late")]}})
    assert [e.id for e in GoogleCalendar(s).events(START, END)] == ["late"]


def test_events_stops_after_ten_pages():
    s = PagedSession({token: {"items": [item(id=f"e{token}")], "nextPageToken": "again"}
                      for token in (None, "again")})
    events = GoogleCalendar(s).events(START, END)
    assert len(s.calls) == 10 and len(events) == 10


def test_add_sends_a_timed_event_with_offsets():
    s = FakeSession(body=item())
    start = datetime(2026, 12, 7, 18, 0, tzinfo=TZ)
    e = GoogleCalendar(s).add("presentation", start, start + timedelta(hours=1), all_day=False)
    call = s.calls[0]
    assert call.method == "POST" and call.url.endswith("/calendars/primary/events")
    assert call.json["summary"] == "presentation"
    assert call.json["start"] == {"dateTime": "2026-12-07T18:00:00+02:00"}
    assert call.json["end"] == {"dateTime": "2026-12-07T19:00:00+02:00"}
    assert e.title == "presentation"


def test_add_sends_an_all_day_event_with_dates():
    s = FakeSession(body=item(start={"date": "2026-12-11"}, end={"date": "2026-12-12"}))
    day = datetime(2026, 12, 11, tzinfo=TZ)
    GoogleCalendar(s).add("dentist", day, day + timedelta(days=1), all_day=True)
    assert s.calls[0].json["start"] == {"date": "2026-12-11"} and s.calls[0].json["end"] == {"date": "2026-12-12"}


def test_delete_sends_no_emails():
    s = FakeSession(status=204)
    GoogleCalendar(s).delete("abc_20261207T160000Z")
    call = s.calls[0]
    assert call.method == "DELETE" and call.url.endswith("/calendars/primary/events/abc_20261207T160000Z")
    assert call.params == {"sendUpdates": "none"}


def test_delete_says_it_removed_it():
    assert GoogleCalendar(FakeSession(status=204)).delete("e1") is True


@pytest.mark.parametrize("status", [404, 410])
def test_deleting_an_event_that_is_already_gone_is_not_an_error(status):
    s = FakeSession(status=status)
    assert GoogleCalendar(s).delete("e1") is False  # removed somewhere else since it was listed
    assert s.calls[0].method == "DELETE" and s.calls[0].params == {"sendUpdates": "none"}


def test_a_missing_calendar_still_says_cant_reach():
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(FakeSession(status=404)).events(START, END)  # only a delete takes a 404 as "gone"


@pytest.mark.parametrize("session", [FakeSession(raises=RefreshError("invalid_grant")), FakeSession(status=401),
                                     FakeSession(status=403)])
def test_a_refused_sign_in_says_not_connected(session):
    with pytest.raises(CalendarError, match="isn't connected yet"):
        GoogleCalendar(session).events(START, END)


@pytest.mark.parametrize("session", [FakeSession(raises=TransportError("offline while refreshing")),
                                     FakeSession(raises=requests.ConnectionError()),
                                     FakeSession(raises=requests.Timeout()), FakeSession(status=503)])
def test_no_network_says_cant_reach(session):
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(session).delete("e1")


NOT_JSON = requests.exceptions.JSONDecodeError("Expecting value", "<html>", 0)  # a web page answered, not Google


@pytest.mark.parametrize("body", [NOT_JSON, ["not", "an", "object"], "sign in to the hotel wifi"])
def test_an_answer_that_is_not_googles_json_says_cant_reach(body):
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(FakeSession(body=body)).events(START, END)
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(FakeSession(body=body)).delete("e1")


def test_events_that_are_not_a_list_say_cant_reach():
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(FakeSession(body={"items": {"id": "x"}})).events(START, END)


@pytest.mark.parametrize("broken", [{"id": "x"}, item(id="x", start={}), item(id="x", start={"dateTime": "soon"}),
                                    item(id="x", start="soon"), {k: v for k, v in item().items() if k != "id"},
                                    item(id="x", summary=7), "not an event"])
def test_an_event_that_cant_be_read_is_left_out_and_logged(broken, caplog):
    s = FakeSession(body={"items": [item(id="before"), broken, item(id="after")]})
    with caplog.at_level("WARNING"):
        events = GoogleCalendar(s).events(START, END)
    assert [e.id for e in events] == ["before", "after"]  # the rest of the list survives
    assert "left out" in caplog.text


@pytest.mark.parametrize("body", [NOT_JSON, {"kind": "not an event"}])
def test_an_add_answered_with_something_else_says_cant_reach(body):
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(FakeSession(body=body)).add("presentation", START, START + timedelta(hours=1), all_day=False)


def test_connect_without_token_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setattr(gcal, "InstalledAppFlow", None)  # a browser sign-in must never start here
    assert gcal.connect(tmp_path / "google_token.json") is None


def test_connect_without_client_is_none(tmp_path, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    (tmp_path / "google_token.json").write_text("{}")
    assert gcal.connect(tmp_path / "google_token.json") is None


def test_connect_with_an_unreadable_token_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    (tmp_path / "google_token.json").write_text("not json")
    assert gcal.connect(tmp_path / "google_token.json") is None


def test_an_all_day_event_before_1970_is_left_out_not_fatal(monkeypatch):
    # On Windows astimezone() raises OSError (or OverflowError) for such dates; make it so on any platform.
    import jarvis.gcal as gcal
    real = gcal._event

    def picky(raw, own=True):
        if raw.get("id") == "old":
            raise OSError("[Errno 22] Invalid argument")
        return real(raw, own)

    monkeypatch.setattr(gcal, "_event", picky)
    old = item(id="old", start={"date": "1950-05-05"}, end={"date": "1950-05-06"})
    events = GoogleCalendar(FakeSession(body={"items": [item(id="a"), old, item(id="b")]})).events(START, END)
    assert [e.id for e in events] == ["a", "b"]
    real_old = item(id="old2", start={"date": "1950-05-05"}, end={"date": "1950-05-06"})
    events = GoogleCalendar(FakeSession(body={"items": [item(id="a"), real_old]})).events(START, END)
    assert "a" in [e.id for e in events]


# --- every calendar ticked in Google Calendar ---------------------------------------------------------------


class RoutedSession(FakeSession):
    """Answers by url: `routes` maps a url (or url suffix) to a body, a status int or an exception."""

    def __init__(self, routes):
        super().__init__()
        self.routes = routes

    def request(self, method, url, params=None, json=None, timeout=None):
        assert timeout is not None
        self.calls.append(Call(method, url, dict(params or {}), json))
        for key, answer in self.routes.items():
            if url == key or url.endswith(key):
                if isinstance(answer, Exception):
                    raise answer
                if isinstance(answer, int):
                    return Response(answer, {})
                return Response(200, answer)
        raise AssertionError(f"unexpected call {method} {url}")


def cal(id, **kw):
    return {"id": id, "selected": True, **kw}


def ev_url(id):
    return f"https://www.googleapis.com/calendar/v3/calendars/{id}/events"


def test_events_read_every_ticked_calendar_merged_by_start(caplog):
    s = RoutedSession({
        LIST_URL: {"items": [cal("me@x.com", primary=True), cal("school@group.calendar.google.com"),
                             cal("off@x.com", selected=False), {"id": "nosel@x.com"},
                             cal("gone@x.com", deleted=True), cal("hid@x.com", hidden=True)]},
        ev_url("me%40x.com"): {"items": [item(id="mine", start={"dateTime": "2026-12-07T18:00:00+02:00"},
                                              end={"dateTime": "2026-12-07T19:00:00+02:00"})]},
        ev_url("school%40group.calendar.google.com"): {"items": [
            item(id="lesson", summary="physics", start={"dateTime": "2026-12-07T09:00:00+02:00"},
                 end={"dateTime": "2026-12-07T10:00:00+02:00"}, organizer={"email": "school"})]},
    })
    events = GoogleCalendar(s).events(START, END)
    assert [e.id for e in events] == ["lesson", "mine"]
    assert [e.own for e in events] == [False, True]
    urls = [c.url for c in s.calls]
    assert urls[0] == LIST_URL and len(urls) == 3  # unticked, deleted and hidden calendars are not read
    ev = [c for c in s.calls if c.url != LIST_URL]
    assert all(c.params["singleEvents"] == "true" and c.params["timeMin"] == START.isoformat() for c in ev)


def test_events_page_through_each_calendar():
    class S(RoutedSession):
        def request(self, method, url, params=None, json=None, timeout=None):
            if url.endswith("school%40x.com/events"):
                self.calls.append(Call(method, url, dict(params or {}), json))
                if (params or {}).get("pageToken") == "t":
                    return Response(200, {"items": [item(id="p2")]})
                return Response(200, {"items": [item(id="p1")], "nextPageToken": "t"})
            return super().request(method, url, params, json, timeout)

    s = S({LIST_URL: {"items": [cal("school@x.com")]}})
    assert [e.id for e in GoogleCalendar(s).events(START, END)] == ["p1", "p2"]


def test_at_most_fifteen_calendars_are_read_and_the_primary_is_kept():
    items = [cal(f"c{i}@x.com") for i in range(20)] + [cal("me@x.com", primary=True)]
    routes = {LIST_URL: {"items": items}, "/events": {"items": []}}
    s = RoutedSession(routes)
    GoogleCalendar(s).events(START, END)
    event_calls = [c for c in s.calls if c.url != LIST_URL]
    assert len(event_calls) == 15 and any("me%40x.com" in c.url for c in event_calls)


@pytest.mark.parametrize("answer", [403, RefreshError("invalid_scope: Bad Request")])
def test_without_the_calendarlist_scope_only_the_primary_calendar_is_read(answer, caplog):
    s = RoutedSession({LIST_URL: answer, "/calendars/primary/events": {"items": [item()]}})
    g = GoogleCalendar(s)
    with caplog.at_level("WARNING"):
        (e,) = g.events(START, END)
        g.events(START, END)
    assert e.own is True
    assert caplog.text.count("setup") == 1 and "again" in caplog.text  # one warning, not one per question


@pytest.mark.parametrize("status", [404, 403, 500])
def test_a_calendar_that_fails_to_list_is_skipped(status, caplog):
    s = RoutedSession({
        LIST_URL: {"items": [cal("me@x.com", primary=True), cal("bad@x.com"), cal("ok@x.com")]},
        ev_url("me%40x.com"): {"items": [item(id="mine")]}, ev_url("bad%40x.com"): status,
        ev_url("ok%40x.com"): {"items": [item(id="other")]}})
    with caplog.at_level("WARNING"):
        events = GoogleCalendar(s).events(START, END)
    assert sorted(e.id for e in events) == ["mine", "other"] and "bad" not in caplog.text


@pytest.mark.parametrize("status,msg", [(401, "isn't connected yet"), (503, "can't reach your calendar")])
def test_calendarlist_other_failures_keep_the_usual_errors(status, msg):
    with pytest.raises(CalendarError, match=msg):
        GoogleCalendar(RoutedSession({LIST_URL: status})).events(START, END)


def test_the_primary_calendar_failing_is_still_an_error():
    s = RoutedSession({LIST_URL: {"items": [cal("me@x.com", primary=True)]}, ev_url("me%40x.com"): 500})
    with pytest.raises(CalendarError, match="can't reach your calendar"):
        GoogleCalendar(s).events(START, END)


def test_the_new_scope_is_asked_for():
    assert "https://www.googleapis.com/auth/calendar.calendarlist.readonly" in gcal.SCOPES
    assert "https://www.googleapis.com/auth/calendar.events" in gcal.SCOPES


def test_an_added_event_is_own_and_delete_stays_on_primary():
    assert GoogleCalendar(FakeSession(body=item())).add("x", START, END, all_day=False).own is True


@pytest.mark.parametrize("raw, said", [
    ("Main St 18-214", "Main St 18-214"),
    ("  Central Hall, Main St 1a, Tartu, Estonia ", "Central Hall"),  # only up to the first comma
    ("", ""), (None, ""), (5, ""), ("   ", ""), (", Tartu", ""),
    ("Science hall heat engineering classroom number house", "Science hall heat engineering classroom"),  # about 40, at a word
    ("Ülipikkusesõnaülipikkusesõnaülipikkusesõnaülipikkusesõna", "Ülipikkusesõnaülipikkusesõnaülipikkusesõnaü"[:40]),
])
def test_an_events_place_is_short_enough_to_say(raw, said):
    (e,) = GoogleCalendar(FakeSession(body={"items": [item(location=raw)]})).events(START, END)
    assert e.location == said and len(e.location) <= 40


def test_an_event_without_a_place_has_none():
    (e,) = GoogleCalendar(FakeSession(body={"items": [item()]})).events(START, END)
    assert e.location == ""
