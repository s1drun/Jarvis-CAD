import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import respx

from jarvis.tools.buses import BASE_URL, USER_AGENT, Buses, Plan, fold

# Real answers of Tartu's bus API (captured 2026-12-07 for Tuesday 8 December), trimmed to the stops that matter.
FIXTURES = Path(__file__).parent.parent / "fixtures" / "ridango"
TZ = timezone(timedelta(hours=2))


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def at(hour, minute=0, day=8):
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


def trip_of(stoptimes, line, hhmm):
    for row in stoptimes:
        if row["pattern"]["routeDetails"]["shortName"] == line:
            for t in row["times"]:
                if t["scheduledDeparture"][11:16] == hhmm:
                    return t
    raise KeyError((line, hhmm))


class Api:
    """The bus API on respx. A trip the fixtures don't have is one that never leaves its first stop (lines 7 and 13
    don't go to Tartu Näitused)."""

    def __init__(self, stoptimes=None, extra_trips=None, stops=None, fail=None):
        self.requests = []
        self.stoptimes = stoptimes or {"1:2989:0": load("stoptimes_2989.json"), "1:2990:0": load("stoptimes_2990.json")}
        self.trips = {**load("trips.json"), **(extra_trips or {})}
        self.fail = fail
        self.stops = stops if stops is not None else load("stops.json")

    def __enter__(self):
        self.router = respx.mock(assert_all_called=False)
        self.router.__enter__()
        self.router.get(f"{BASE_URL}/stops").mock(side_effect=self._stops)
        self.router.get(url__regex=rf"{BASE_URL}/stops/.+/stoptimes").mock(side_effect=self._stoptimes)
        self.router.get(f"{BASE_URL}/trips/stoptimes").mock(side_effect=self._trip)
        return self

    def __exit__(self, *exc):
        return self.router.__exit__(*exc)

    def _answer(self, request, body):
        self.requests.append(request)
        if self.fail:
            raise self.fail
        return httpx.Response(200, content=json.dumps(body, ensure_ascii=False).encode("utf-8"))

    def _stops(self, request):
        return self._answer(request, self.stops)

    def _stoptimes(self, request):
        stop = request.url.path.split("/")[-2]
        return self._answer(request, self.stoptimes.get(stop, []))

    def _trip(self, request):
        trip_id = request.url.params["tripId"]
        if trip_id in self.trips:
            return self._answer(request, self.trips[trip_id])
        for stop, rows in self.stoptimes.items():
            for row in rows:
                for t in row["times"]:
                    if t["tripId"] == trip_id:
                        # Trips of one pattern call at the same stops: the fixtures' trip of it stands for them all.
                        same = next((self.trips[u["tripId"]] for r in rows if r["pattern"]["id"] == row["pattern"]["id"]
                                     for u in r["times"] if u["tripId"] in self.trips), None)
                        return self._answer(request, same or [{"stopId": stop, "stopIndex": t["stopIndex"]}])
        return httpx.Response(404)

    def count(self, path):
        return sum(1 for r in self.requests if r.url.path.endswith(path))


def plan(api, arrive_by, not_before=None, buses=None, to="Tartu Näitused"):
    return (buses or Buses()).plan("Raeplats", to, arrive_by, not_before)


def test_the_latest_bus_that_arrives_in_time():
    with Api():
        p = plan(None, at(10, 10))
    assert p.next is None
    assert (p.best.line, p.best.departs, p.best.arrives, p.best.live) == ("31R", at(10, 2), at(10, 8), False)
    assert p.best.stop == "Raeplats"


def test_an_earlier_deadline_takes_an_earlier_bus():
    with Api():
        p = plan(None, at(10, 7))
    assert (p.best.line, p.best.departs, p.best.arrives) == ("6", at(9, 59), at(10, 7))


def test_arriving_exactly_at_the_deadline_counts():
    with Api():
        assert plan(None, at(10, 8)).best.line == "31R"
        assert plan(None, at(10, 7, 8)).best.line == "6"  # one minute short: the 31R gets there at 10:08


def test_names_match_without_case_or_accents():
    with Api():
        assert plan(None, at(10, 10), to="TARTU NAITUSED").best.line == "31R"
        assert Buses().plan("raeplats", "tartu näitused", at(10, 10)).best.line == "31R"
    assert fold("  Tartu   Näitused ") == "tartu naitused"


def test_a_bus_that_passes_the_destination_before_the_stop_is_the_wrong_way():
    # The 6 from Raeplats (other side) at 09:27 calls at Tartu Näitused at 09:20, then Raeplats: it never goes there.
    with Api() as api:
        p = plan(api, at(9, 40), not_before=at(9, 5))
    # counted, the 09:27 from the other stop would be the latest bus; the real one is the 09:19 from the right stop
    assert (p.best.line, p.best.stop, p.best.departs, p.best.arrives) == ("6", "Raeplats", at(9, 19), at(9, 27))


def test_the_other_stop_with_the_same_name_is_asked_too():
    with Api() as api:
        plan(api, at(10, 10))
    stops = {r.url.path.split("/")[-2] for r in api.requests if "/stops/" in r.url.path}
    assert stops == {"1:2989:0", "1:2990:0"}


def test_live_times_are_preferred_and_said():
    rows = load("stoptimes_2989.json")
    late = trip_of(rows, "31R", "10:02")
    late.update(realtime=True, realtimeDeparture="2026-12-08T10:05:00+02:00", departureDelay=180)
    with Api(stoptimes={"1:2989:0": rows, "1:2990:0": []}):
        p = plan(None, at(10, 10))
    # 3 minutes late, so the 31R now gets there at 10:11: too late; the 6 is on time.
    assert p.best.line == "6" and p.best.live is False
    with Api(stoptimes={"1:2989:0": rows, "1:2990:0": []}):
        p = plan(None, at(10, 12))
    assert p.best.line == "31R" and p.best.live is True
    assert (p.best.departs, p.best.arrives) == (at(10, 5), at(10, 11))


def test_a_cancelled_bus_is_skipped():
    rows = load("stoptimes_2989.json")
    trip_of(rows, "31R", "10:02")["canceled"] = True
    with Api(stoptimes={"1:2989:0": rows, "1:2990:0": []}):
        assert plan(None, at(10, 10)).best.line == "6"


def test_not_before_leaves_out_buses_already_gone_and_offers_the_next_one():
    with Api():
        p = plan(None, at(10, 10), not_before=at(10, 3))
    assert p.best is None
    assert (p.next.line, p.next.departs, p.next.arrives) == ("6", at(10, 19), at(10, 27))


def test_nothing_in_the_window_is_a_plan_with_no_bus():
    with Api(stoptimes={"1:2989:0": [], "1:2990:0": []}):
        assert plan(None, at(10, 10)) == Plan(None, None)


def test_trips_are_looked_up_once_and_the_stop_list_once_a_day():
    buses = Buses()
    with Api() as api:
        plan(api, at(10, 10), buses=buses)
        plan(api, at(10, 10), buses=buses)
        assert api.count("/stops") == 1
        first = api.count("/trips/stoptimes")
        assert first == 2  # one question: the 31R is the first that works; the next question looks it up afresh
    with Api() as api:
        plan(api, at(9, 40))
        ids = [r.url.params["tripId"] for r in api.requests if r.url.path.endswith("/trips/stoptimes")]
        assert len(ids) == len(set(ids))


def test_the_stop_list_is_asked_again_after_a_day():
    now = [1_000_000.0]
    buses = Buses(clock=lambda: now[0])
    with Api() as api:
        plan(api, at(10, 10), buses=buses)
        now[0] += 23 * 3600
        plan(api, at(10, 10), buses=buses)
        assert api.count("/stops") == 1
        now[0] += 2 * 3600
        plan(api, at(10, 10), buses=buses)
        assert api.count("/stops") == 2


def test_only_stop_ids_and_times_are_sent_with_a_plain_user_agent():
    with Api() as api:
        plan(api, at(10, 10))
    for r in api.requests:
        assert r.headers["user-agent"] == USER_AGENT == "jarvis-assistant"
        assert r.url.host == "wmb-public-api-tartu.eu-prod.ridango.cloud"
        assert set(r.url.params) <= {"startTime", "timeRange", "numberOfDepartures", "tripId"}


def test_every_request_has_a_short_timeout():
    seen = []

    def factory():
        client = httpx.Client(timeout=5.0)
        seen.append(client.timeout)
        return client

    with Api():
        Buses(client_factory=factory).plan("Raeplats", "Tartu Näitused", at(10, 10))
    assert seen and seen[0].read == 5.0
    assert Buses()._client_factory().timeout.read == 5.0


@pytest.mark.parametrize("fail", [httpx.ConnectError("down"), httpx.ReadTimeout("slow")])
def test_an_unreachable_timetable_is_none_not_an_error(fail):
    with Api(fail=fail):
        assert plan(None, at(10, 10)) is None


def test_an_answer_that_is_an_error_page_is_none():
    with respx.mock() as router:
        router.get(f"{BASE_URL}/stops").mock(return_value=httpx.Response(500))
        assert plan(None, at(10, 10)) is None
    with respx.mock() as router:
        router.get(f"{BASE_URL}/stops").mock(return_value=httpx.Response(200, content=b"<html>sign in</html>"))
        assert plan(None, at(10, 10)) is None


def test_a_trip_that_cannot_be_looked_up_is_none():
    rows = load("stoptimes_2989.json")
    with Api(stoptimes={"1:2989:0": rows, "1:2990:0": []}) as api:
        api.trips = {}
        api.router.get(f"{BASE_URL}/trips/stoptimes").mock(return_value=httpx.Response(500))
        assert plan(None, at(10, 10)) is None


def test_an_unknown_stop_name_is_none():
    with Api():
        assert Buses().plan("Nowhere", "Tartu Näitused", at(10, 10)) is None
        assert Buses().plan("Raeplats", "", at(10, 10)) is None


def test_odd_data_is_none():
    with Api(stoptimes={"1:2989:0": [{"pattern": None, "times": 5}], "1:2990:0": []}):
        assert plan(None, at(10, 10)) is None


def test_a_start_after_the_deadline_never_asks_for_a_negative_time_range():
    # a long walk and a lesson soon: not_before is hours after arrive_by
    with Api() as api:
        p = plan(api, at(10, 10), not_before=at(13, 0))
    ranges = [int(r.url.params["timeRange"]) for r in api.requests if "timeRange" in r.url.params]
    assert ranges and all(x > 0 for x in ranges)
    assert p is not None and p.best is None
