"""Tartu bus times, from the public API behind Tartu's ticket site (Ridango; no key needed).

plan() finds the latest bus from one stop that reaches another by a given time. Only stop ids and times go over
the wire: never where the user lives. It never raises: None means the timetable can't be reached (or the stop
names aren't known), which the caller says as "I can't reach the bus timetable, sir"."""

from __future__ import annotations

import json
import logging
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time as time_of_day, timedelta

import httpx

log = logging.getLogger(__name__)

BASE_URL = "https://wmb-public-api-tartu.eu-prod.ridango.cloud/v1"
USER_AGENT = "jarvis-assistant"
TIMEOUT_S = 5.0
STOPS_TTL_S = 24 * 3600  # the stop list hardly ever changes: asked for once a day
LOOK_BACK = timedelta(minutes=90)  # buses this long before the arrive-by time are looked at
LOOK_AHEAD = timedelta(minutes=30)  # and this long after it, for "the next one gets there at ..."
MAX_DEPARTURES = 60
UNREACHABLE_MSG = "I can't reach the bus timetable, sir."


@dataclass(frozen=True)
class Ride:
    line: str  # "31R"
    departs: datetime  # from the boarding stop (offset-aware); the live time when there is one
    arrives: datetime  # at the destination stop
    live: bool  # the times are live ones, not just the timetable
    stop: str  # the boarding stop's name


@dataclass(frozen=True)
class Plan:
    best: Ride | None  # the latest bus that gets there by the arrive-by time (and leaves no earlier than asked)
    next: Ride | None  # when there is none: the first bus after that, which gets there late


@dataclass(frozen=True)
class _Departure:
    stop_id: str
    scheduled: time_of_day  # the timetable's time: how a stop that a trip calls at twice is told apart
    pattern: str
    line: str
    trip_id: str
    departs: datetime
    live: bool


def fold(name: str) -> str:
    """A stop name for comparing: no case, no accents ("Näitused" = "naitused"), single spaces."""
    plain = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return " ".join(plain.casefold().split())


class Buses:
    def __init__(self, client_factory: Callable[[], httpx.Client] | None = None,
                 clock: Callable[[], float] = time.time):
        self._client_factory = client_factory or (
            lambda: httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT}))
        self.clock = clock
        self._stops: tuple[float, list[dict]] | None = None

    def plan(self, from_name: str, to_name: str, arrive_by: datetime,
             not_before: datetime | None = None) -> Plan | None:
        """The latest bus from the stop(s) named `from_name` that reaches those named `to_name` by `arrive_by`
        and leaves no earlier than `not_before`; `next` is the first bus after `not_before` (it gets there late)
        when no bus makes it. None: the timetable can't be reached."""
        try:
            with self._client_factory() as client:
                return _Search(self, client, from_name, to_name, arrive_by, not_before).run()
        except Exception as e:  # noqa: BLE001 - a broken timetable must never break an answer
            log.warning("bus timetable unavailable: %s", type(e).__name__)
            return None

    def stops(self, client: httpx.Client) -> list[dict]:
        now = self.clock()
        if self._stops is None or now - self._stops[0] > STOPS_TTL_S:
            self._stops = (now, [s for s in _get(client, "/stops") if isinstance(s, dict)])
        return self._stops[1]


def _get(client: httpx.Client, path: str, **params):
    r = client.get(BASE_URL + path, params=params or None)
    r.raise_for_status()
    return _json(r)


def _json(r: httpx.Response):
    return json.loads(r.content.decode("utf-8"))  # the API doesn't say it's UTF-8: "Näitused" must not break


def _time_of_day(value) -> time_of_day | None:
    try:
        return datetime.fromisoformat(value).timetz()
    except (TypeError, ValueError):
        return None


class _Search:
    """One question: its trip lookups are kept for its own length only."""

    def __init__(self, buses: Buses, client: httpx.Client, from_name: str, to_name: str, arrive_by: datetime,
                 not_before: datetime | None):
        self.client, self.arrive_by = client, arrive_by
        stops = buses.stops(client)
        self.names = {s["id"]: s["name"] for s in stops}
        self.board = [s["id"] for s in stops if fold(s["name"]) == fold(from_name)]
        self.dest = {s["id"] for s in stops if fold(s["name"]) == fold(to_name)}
        if not self.board or not self.dest:
            raise LookupError("no stop with that name")
        self.start = max(not_before, arrive_by - LOOK_BACK) if not_before else arrive_by - LOOK_BACK
        self.end = max(arrive_by, self.start) + LOOK_AHEAD  # never before the start: a long walk and a lesson soon
        self._trips: dict[str, list[dict]] = {}
        self._wrong_way: set[tuple[str, str]] = set()  # (pattern, stop) known not to reach the destination

    def run(self) -> Plan:
        departures = sorted(self._departures(), key=lambda d: d.departs)
        for d in reversed([d for d in departures if d.departs <= self.arrive_by]):
            ride = self._ride(d)
            if ride is not None and ride.arrives <= self.arrive_by:
                return Plan(ride, None)
        for d in departures:
            ride = self._ride(d)
            if ride is not None:
                return Plan(None, ride)
        return Plan(None, None)

    def _departures(self) -> list[_Departure]:
        found = []
        for stop_id in self.board:
            rows = _get(self.client, f"/stops/{stop_id}/stoptimes", startTime=int(self.start.timestamp()),
                        timeRange=int((self.end - self.start).total_seconds()), numberOfDepartures=MAX_DEPARTURES)
            for row in rows:
                pattern = row["pattern"]
                line = str(pattern["routeDetails"]["shortName"])
                for t in row["times"]:
                    if t.get("canceled") or not t.get("tripId"):
                        continue
                    live = t.get("realtime") is True and bool(t.get("realtimeDeparture"))
                    departs = datetime.fromisoformat(t["realtimeDeparture" if live else "scheduledDeparture"])
                    if self.start <= departs <= self.end:
                        scheduled = datetime.fromisoformat(t["scheduledDeparture"]).timetz()
                        found.append(_Departure(stop_id, scheduled, str(pattern.get("id") or line), line,
                                                t["tripId"], departs, live))
        return found

    def _ride(self, d: _Departure) -> Ride | None:
        if (d.pattern, d.stop_id) in self._wrong_way:
            return None
        if d.trip_id not in self._trips:
            trip = _get(self.client, "/trips/stoptimes", tripId=d.trip_id)
            self._trips[d.trip_id] = sorted((e for e in trip if isinstance(e, dict)), key=lambda e: e["stopIndex"])
        seq = self._trips[d.trip_id]
        calls = [i for i, e in enumerate(seq) if e["stopId"] == d.stop_id]  # (stopIndex differs between the two answers)
        at = next((i for i in calls if _time_of_day(seq[i].get("scheduledDeparture")) == d.scheduled),
                  calls[0] if calls else None)
        # Only a stop AFTER the boarding one counts: a bus that passes the destination first goes the wrong way.
        to = next((e for e in seq[at + 1:] if e["stopId"] in self.dest), None) if at is not None else None
        if to is None:
            self._wrong_way.add((d.pattern, d.stop_id))
            return None
        kind = "realtime" if d.live else "scheduled"
        try:
            ride = (datetime.fromisoformat(to[f"{kind}Arrival"]) - datetime.fromisoformat(seq[at][f"{kind}Departure"]))
        except (KeyError, TypeError, ValueError):  # no live times on this trip: its timetable will do
            ride = (datetime.fromisoformat(to["scheduledArrival"])
                    - datetime.fromisoformat(seq[at]["scheduledDeparture"]))
        # The trip's own times can be of another day: only how long it rides is used, from the departure asked for.
        return Ride(d.line, d.departs, d.departs + ride, d.live, self.names.get(d.stop_id, ""))
