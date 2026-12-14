import httpx
import respx

from jarvis.tools.weather import get_weather

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FC = "https://api.open-meteo.com/v1/forecast"

GEO_OK = {"results": [{"name": "Tallinn", "country": "Estonia", "latitude": 59.44, "longitude": 24.75}]}


def forecast(hourly_probs=None):
    times = [f"2026-12-04T{h:02d}:00" for h in range(24)] + [f"2026-12-05T{h:02d}:00" for h in range(24)]
    probs = hourly_probs or [0] * 48
    return {
        "current": {"time": "2026-12-04T10:15", "temperature_2m": 3.4, "apparent_temperature": -0.6,
                    "weather_code": 61, "wind_speed_10m": 18.0},
        "hourly": {"time": times, "precipitation_probability": probs},
        "daily": {"time": ["2026-12-04", "2026-12-05"], "temperature_2m_max": [4.0, 6.5],
                  "temperature_2m_min": [-1.0, 2.0], "precipitation_probability_max": [80, 10],
                  "weather_code": [61, 3]},
    }


@respx.mock
def test_current_weather_parsed():
    probs = [0] * 48
    probs[8] = 80   # the day's 80% was at 08:00, before now (10:15)
    probs[15] = 40
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast(probs)))
    w = get_weather("Tallinn")
    assert w["location"] == "Tallinn, Estonia"
    assert w["when"] == "now"
    assert w["temperature"] == 3.4
    assert w["feels_like"] == -0.6
    assert w["condition"] == "light rain"
    assert w["high"] == 4.0 and w["low"] == -1.0
    assert w["precip_chance"] == 40
    assert w["wind_kmh"] == 18.0
    assert w["rain_starts"] is None


@respx.mock
def test_tomorrow_uses_daily_index_1():
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast()))
    w = get_weather("Tallinn", when="tomorrow")
    assert w["when"] == "tomorrow"
    assert w["high"] == 6.5 and w["low"] == 2.0
    assert w["precip_chance"] == 10
    assert w["condition"] == "overcast"


@respx.mock
def test_unknown_city_returns_error():
    respx.get(GEO).mock(return_value=httpx.Response(200, json={}))
    assert get_weather("Atlantis") == {"error": "I couldn't find Atlantis"}


@respx.mock
def test_network_error_returns_error():
    respx.get(GEO).mock(side_effect=httpx.ConnectError("down"))
    w = get_weather("Tallinn")
    assert set(w) == {"error"}


@respx.mock
def test_rain_starts_first_hour_over_50pct():
    probs = [0] * 48
    probs[8] = 90   # before now (10:15) -> ignored
    probs[14] = 40
    probs[16] = 70
    probs[17] = 90
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast(probs)))
    assert get_weather("Tallinn")["rain_starts"] == "16:00"


@respx.mock
def test_late_evening_sees_rain_that_starts_after_midnight():
    probs = [0] * 48
    probs[24] = 95  # 00:00 on the 5th, three quarters of an hour away
    late = forecast(probs)
    late["current"]["time"] = "2026-12-04T23:15"
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=late))
    for when in ("now", "today"):
        w = get_weather("Tallinn", when=when)
        assert w["rain_starts"] == "00:00"
        assert w["rain_starts_day"] == "tomorrow"


@respx.mock
def test_rain_starts_says_which_day():
    probs = [0] * 48
    probs[16] = 70       # 16:00 today
    probs[24 + 9] = 80   # 09:00 tomorrow
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast(probs)))
    today = get_weather("Tallinn", when="today")
    assert (today["rain_starts"], today["rain_starts_day"]) == ("16:00", "today")
    tomorrow = get_weather("Tallinn", when="tomorrow")
    assert (tomorrow["rain_starts"], tomorrow["rain_starts_day"]) == ("09:00", "tomorrow")
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast()))
    assert get_weather("Tallinn")["rain_starts_day"] is None


@respx.mock
def test_morning_does_not_report_tomorrows_rain_as_todays():
    probs = [0] * 48
    probs[24 + 1] = 90   # 01:00 tomorrow: more than half a day after 10:15
    probs[24 + 14] = 90  # 14:00 tomorrow
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast(probs)))
    assert get_weather("Tallinn", when="today")["rain_starts"] is None


@respx.mock
def test_afternoon_sees_rain_in_the_small_hours_but_not_tomorrow_afternoon():
    probs = [0] * 48
    probs[24 + 14] = 90  # 14:00 tomorrow: said as "14:00" at 15:15 it would sound like it had passed
    afternoon = forecast(probs)
    afternoon["current"]["time"] = "2026-12-04T15:15"
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=afternoon))
    assert get_weather("Tallinn")["rain_starts"] is None
    probs[24 + 2] = 90   # 02:00 tomorrow, eleven hours away
    afternoon = forecast(probs)
    afternoon["current"]["time"] = "2026-12-04T15:15"
    respx.get(FC).mock(return_value=httpx.Response(200, json=afternoon))
    w = get_weather("Tallinn")
    assert (w["rain_starts"], w["rain_starts_day"]) == ("02:00", "tomorrow")


@respx.mock
def test_chance_of_rain_today_leaves_out_the_hours_already_past():
    probs = [0] * 48
    probs[7:10] = [90, 90, 90]  # a wet morning, long over by 21:15
    evening = forecast(probs)
    evening["current"]["time"] = "2026-12-04T21:15"
    evening["daily"]["precipitation_probability_max"] = [90, 10]
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=evening))
    for when in ("now", "today"):
        w = get_weather("Tallinn", when=when)
        assert w["precip_chance"] == 0
        assert w["rain_starts"] is None


@respx.mock
def test_chance_of_rain_is_the_highest_still_to_come():
    probs = [0] * 48
    probs[8] = 95   # before now (10:15) -> ignored
    probs[16] = 70
    probs[17] = 85
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast(probs)))
    assert get_weather("Tallinn")["precip_chance"] == 85
    late = forecast([0] * 24 + [95] + [0] * 23)  # 95% from midnight, asked at 23:15
    late["current"]["time"] = "2026-12-04T23:15"
    late["daily"]["precipitation_probability_max"] = [5, 95]
    respx.get(FC).mock(return_value=httpx.Response(200, json=late))
    assert get_weather("Tallinn")["precip_chance"] == 95


@respx.mock
def test_chance_of_rain_falls_back_to_the_days_when_no_hour_has_one():
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast([None] * 48)))
    assert get_weather("Tallinn")["precip_chance"] == 80


def winter(temperature, code):
    """A forecast with precipitation likely from 23:00, at that temperature and with that hour's weather code."""
    probs = [0] * 48
    probs[23] = 80
    fc = forecast(probs)
    fc["current"].update(time="2026-12-04T21:15", temperature_2m=temperature, weather_code=code)
    fc["hourly"]["temperature_2m"] = [temperature] * 48
    fc["hourly"]["weather_code"] = [3] * 23 + [code] + [3] * 24
    return fc


@respx.mock
def test_snow_is_not_called_rain():
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    route = respx.get(FC).mock(return_value=httpx.Response(200, json=winter(-4.0, 71)))
    w = get_weather("Tallinn")
    assert w["condition"] == "light snow"
    assert (w["rain_starts"], w["precip_kind"]) == ("23:00", "snow")
    asked = route.calls.last.request.url.params["hourly"].split(",")
    assert "weather_code" in asked and "temperature_2m" in asked


@respx.mock
def test_precip_kind_goes_by_the_hours_weather_code_then_by_frost():
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))

    def kind(fc, **kwargs):
        respx.get(FC).mock(return_value=httpx.Response(200, json=fc))
        return get_weather("Tallinn", **kwargs)["precip_kind"]

    assert kind(winter(1.0, 73)) == "snow"    # wet snow just above zero: the code says snow
    assert kind(winter(-1.0, 66)) == "rain"   # freezing rain is still rain
    assert kind(winter(3.0, 61)) == "rain"
    assert kind(winter(-4.0, 3)) == "snow"    # no precipitation code for that hour: frost decides
    assert kind(winter(4.0, 3)) == "rain"
    assert kind(winter(28.0, 3), units="imperial") == "snow"   # Fahrenheit: below 32
    assert kind(winter(40.0, 3), units="imperial") == "rain"
    assert kind(winter(40.0, None), units="imperial") == "rain"


@respx.mock
def test_precip_kind_without_hourly_codes_or_any_precipitation():
    probs = [0] * 48
    probs[16] = 70
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast(probs)))
    assert get_weather("Tallinn")["precip_kind"] == "rain"  # the answer lacks the hourly codes: still an answer
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast()))
    assert get_weather("Tallinn")["precip_kind"] is None


@respx.mock
def test_imperial_requests_fahrenheit():
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    route = respx.get(FC).mock(return_value=httpx.Response(200, json=forecast()))
    get_weather("Tallinn", units="imperial")
    assert route.calls.last.request.url.params["temperature_unit"] == "fahrenheit"


GEO_TARTU = {"results": [
    {"name": "Tartus", "country": "Syria", "latitude": 34.89, "longitude": 35.89},
    {"name": "Tartu", "country": "Estonia", "latitude": 58.38, "longitude": 26.72},
]}


@respx.mock
def test_exact_name_match_beats_first_result():
    geo = respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_TARTU))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast()))
    assert get_weather("tartu")["location"] == "Tartu, Estonia"
    assert int(geo.calls[0].request.url.params["count"]) >= 5


@respx.mock
def test_city_comma_country_searches_city_and_prefers_country():
    geo = respx.get(GEO).mock(return_value=httpx.Response(200, json={"results": [
        {"name": "Paris", "country": "United States", "latitude": 33.66, "longitude": -95.55},
        {"name": "Paris", "country": "France", "latitude": 48.85, "longitude": 2.35},
    ]}))
    respx.get(FC).mock(return_value=httpx.Response(200, json=forecast()))
    assert get_weather("Paris, France")["location"] == "Paris, France"
    assert geo.calls[0].request.url.params["name"] == "Paris"


# --- forecasts for a weekday, the weekend and the week ---------------------------------------

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def week_forecast(start="2026-12-11", days=8, codes=None, highs=None, lows=None, chances=None):
    """An Open-Meteo answer of `days` days from `start` (2026-12-11 is a Friday)."""
    import datetime as dt
    first = dt.date.fromisoformat(start)
    dates = [(first + dt.timedelta(days=i)).isoformat() for i in range(days)]
    fc = forecast()
    fc["current"]["time"] = f"{start}T10:15"
    fc["hourly"] = {"time": [f"{d}T{h:02d}:00" for d in dates for h in range(24)],
                    "precipitation_probability": [0] * (24 * days)}
    fc["daily"] = {
        "time": dates,
        "temperature_2m_max": highs or [4.0 + i for i in range(days)],
        "temperature_2m_min": lows or [-1.0 + i for i in range(days)],
        "precipitation_probability_max": chances or [10] * days,
        "weather_code": codes or [3] * days,
    }
    return fc


def ask(when, fc, units="metric"):
    respx.get(GEO).mock(return_value=httpx.Response(200, json=GEO_OK))
    route = respx.get(FC).mock(return_value=httpx.Response(200, json=fc))
    return get_weather("Tallinn", when=when, units=units), route


@respx.mock
def test_light_requests_still_ask_for_two_days_and_longer_ones_for_eight():
    for when in ("now", "today", "tomorrow", "nonsense"):
        _, route = ask(when, forecast())
        assert route.calls.last.request.url.params["forecast_days"] == "2"
    for when in ("week", "weekend", "friday", "sunday"):
        _, route = ask(when, week_forecast())
        assert route.calls.last.request.url.params["forecast_days"] == "8"


@respx.mock
def test_a_weekday_is_shaped_like_tomorrow_plus_its_name():
    codes = [3, 3, 3, 3, 3, 61, 3, 3]
    w, _ = ask("monday", week_forecast(codes=codes, chances=[10, 10, 10, 10, 10, 85, 10, 10]))
    assert w == {
        "location": "Tallinn, Estonia", "when": "monday", "day": "Monday",
        "temperature": None, "feels_like": None, "condition": "overcast",
        "high": 7.0, "low": 2.0, "precip_chance": 10, "wind_kmh": None,
        "rain_starts": None, "rain_starts_day": None, "precip_kind": None,
    }
    # Friday 2026-12-11: the next Monday is index 3; Saturday is index 1 and rainy
    w, _ = ask("saturday", week_forecast(codes=[3, 61] + [3] * 6, chances=[10, 85] + [10] * 6))
    assert (w["condition"], w["precip_chance"], w["precip_kind"]) == ("light rain", 85, "rain")


@respx.mock
def test_a_weekday_is_the_next_such_day_and_today_when_today_is_that_day():
    # Friday 2026-12-11: highs are 4, 5, 6 ... so index i has high 4 + i
    for name, index in (("friday", 0), ("saturday", 1), ("sunday", 2), ("monday", 3), ("thursday", 6)):
        w, _ = ask(name, week_forecast())
        assert w["high"] == 4.0 + index, name
        assert w["day"] == name.capitalize()


@respx.mock
def test_a_weekday_in_snow_weather_says_snow():
    w, _ = ask("friday", week_forecast(codes=[73] + [3] * 7, chances=[90] + [10] * 7))
    assert (w["condition"], w["precip_kind"]) == ("snow", "snow")


@respx.mock
def test_week_is_seven_compact_days_with_today_and_tomorrow_named():
    codes = [3, 3, 61, 71, 3, 3, 0, 0]
    chances = [10, 10, 80, 90, 10, 10, 0, 0]
    w, _ = ask("week", week_forecast(codes=codes, chances=chances))
    assert set(w) == {"location", "when", "days"}
    assert (w["location"], w["when"]) == ("Tallinn, Estonia", "week")
    assert [d["day"] for d in w["days"]] == ["today", "tomorrow", "Sunday", "Monday", "Tuesday", "Wednesday",
                                              "Thursday"]
    assert w["days"][2] == {"day": "Sunday", "date": "2026-12-13", "condition": "light rain", "high": 6.0,
                            "low": 1.0, "precip_chance": 80, "precip_kind": "rain"}
    assert w["days"][3]["precip_kind"] == "snow"
    assert w["days"][0]["precip_kind"] is None and w["days"][0]["date"] == "2026-12-11"


@respx.mock
def test_weekend_is_the_coming_saturday_and_sunday():
    w, _ = ask("weekend", week_forecast())  # a Friday: Saturday is tomorrow
    assert [(d["day"], d["date"]) for d in w["days"]] == [("tomorrow", "2026-12-12"), ("Sunday", "2026-12-13")]
    w, _ = ask("weekend", week_forecast(start="2026-12-07"))  # a Monday
    assert [d["date"] for d in w["days"]] == ["2026-12-12", "2026-12-13"]
    assert [d["day"] for d in w["days"]] == ["Saturday", "Sunday"]


@respx.mock
def test_weekend_on_a_saturday_is_today_and_tomorrow_and_on_a_sunday_today():
    w, _ = ask("weekend", week_forecast(start="2026-12-12"))
    assert [(d["day"], d["date"]) for d in w["days"]] == [("today", "2026-12-12"), ("tomorrow", "2026-12-13")]
    w, _ = ask("weekend", week_forecast(start="2026-12-13"))
    assert [(d["day"], d["date"]) for d in w["days"]] == [("today", "2026-12-13")]


@respx.mock
def test_longer_forecasts_work_with_a_shorter_answer():
    w, _ = ask("week", week_forecast(days=3))
    assert len(w["days"]) == 3
    w, _ = ask("thursday", week_forecast(days=3))  # not in the answer: an error, never a crash
    assert set(w) == {"error"}


@respx.mock
def test_an_invalid_when_still_means_now_and_case_is_ignored():
    w, _ = ask("fortnight", week_forecast())
    assert w["when"] == "now" and w["temperature"] == 3.4
    w, _ = ask("Friday", week_forecast())
    assert w["day"] == "Friday"
