import http.client
import threading
from unittest.mock import MagicMock

import pytest
import requests
from spotipy.exceptions import SpotifyException
from spotipy.oauth2 import SpotifyOauthError

from jarvis.tools.spotify import NO_DEVICE_MSG, UNKNOWN, SpotifyController

ACTIVE = {"devices": [{"id": "pc", "type": "Computer", "is_active": True, "name": "PC", "volume_percent": 60}]}


def search_result(artist_name="Daft Punk", track=True):
    return {
        "artists": {"items": [{"name": artist_name, "uri": "spotify:artist:dp"}]},
        "tracks": {"items": [{"name": "Around the World", "uri": "spotify:track:atw",
                              "artists": [{"name": "Daft Punk"}]}] if track else []},
        "albums": {"items": []},
        "playlists": {"items": [None]},
    }


@pytest.fixture
def sp():
    m = MagicMock()
    m.devices.return_value = ACTIVE
    return m


def test_play_artist_uses_context_uri(sp):
    sp.search.return_value = search_result("Daft Punk")
    msg = SpotifyController(sp).play("daft punk")
    sp.start_playback.assert_called_once_with(device_id="pc", context_uri="spotify:artist:dp")
    assert "Daft Punk" in msg


def test_play_track_uses_uris(sp):
    sp.search.return_value = search_result("Someone Else")
    msg = SpotifyController(sp).play("around the world")
    sp.start_playback.assert_called_once_with(device_id="pc", uris=["spotify:track:atw"])
    assert msg == "Playing Around the World by Daft Punk"


def test_play_nothing_found(sp):
    sp.search.return_value = {"tracks": {"items": []}, "artists": {"items": []},
                              "albums": {"items": []}, "playlists": {"items": []}}
    assert "couldn't find" in SpotifyController(sp).play("zzzz").lower()
    sp.start_playback.assert_not_called()


def test_no_devices_message(sp):
    sp.devices.return_value = {"devices": []}
    sp.search.return_value = search_result()
    assert SpotifyController(sp).play("daft punk") == NO_DEVICE_MSG
    assert SpotifyController(sp).pause() == NO_DEVICE_MSG


def test_falls_back_to_computer_device(sp):
    sp.devices.return_value = {"devices": [
        {"id": "phone", "type": "Smartphone", "is_active": False, "volume_percent": 50},
        {"id": "pc", "type": "Computer", "is_active": False, "volume_percent": 50},
    ]}
    sp.search.return_value = search_result()
    SpotifyController(sp).play("daft punk")
    assert sp.start_playback.call_args.kwargs["device_id"] == "pc"


def test_play_liked_shuffles_saved_tracks(sp):
    sp.current_user_saved_tracks.return_value = {"items": [
        {"track": {"uri": f"spotify:track:{i}"}} for i in range(5)]}
    SpotifyController(sp).play_liked()
    uris = sp.start_playback.call_args.kwargs["uris"]
    assert sorted(uris) == sorted(f"spotify:track:{i}" for i in range(5))


def test_volume_step_up_clamped(sp):
    sp.devices.return_value = {"devices": [{"id": "pc", "type": "Computer", "is_active": True, "volume_percent": 95}]}
    SpotifyController(sp).volume(step="up")
    sp.volume.assert_called_once_with(100, device_id="pc")


def test_duck_and_restore_volume(sp):
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 60}}
    c = SpotifyController(sp)
    c.duck(0.3)
    sp.volume.assert_called_with(18, device_id="pc")
    c.restore()
    sp.volume.assert_called_with(60, device_id="pc")


def test_duck_skipped_when_not_playing(sp):
    sp.current_playback.return_value = {"is_playing": False, "device": {"id": "pc", "volume_percent": 60}}
    c = SpotifyController(sp)
    c.duck(0.3)
    c.restore()
    sp.volume.assert_not_called()


def test_restore_without_duck_noop(sp):
    SpotifyController(sp).restore()
    sp.volume.assert_not_called()


def test_duck_swallows_errors(sp):
    sp.current_playback.side_effect = SpotifyException(500, -1, "boom")
    SpotifyController(sp).duck(0.3)  # must not raise


RESTRICTED = SpotifyException(
    403, -1, "https://api.spotify.com/v1/me/player/pause?device_id=abc:\n Player command failed: Restriction violated")


@pytest.mark.parametrize("method, call, expected", [
    ("pause", "pause_playback", "It's already paused"),
    ("resume", "start_playback", "It's already playing"),
    ("next", "next_track", "Spotify won't allow that right now"),
])
def test_restriction_violated_is_spoken_plainly(sp, method, call, expected):
    getattr(sp, call).side_effect = RESTRICTED
    assert getattr(SpotifyController(sp), method)() == expected


def test_spotify_error_never_reads_out_url(sp):
    sp.pause_playback.side_effect = SpotifyException(
        502, -1, "https://api.spotify.com/v1/me/player/pause?device_id=abc:\n Bad gateway")
    msg = SpotifyController(sp).pause()
    assert "http" not in msg
    assert "Bad gateway" in msg


def test_now_playing(sp):
    sp.current_playback.return_value = {"is_playing": True, "item": {"name": "One More Time",
                                                                     "artists": [{"name": "Daft Punk"}]}}
    assert SpotifyController(sp).now_playing() == "Now playing: One More Time by Daft Punk"


def test_volume_while_ducked_survives_restore(sp):
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 60}}
    sp.devices.return_value = {"devices": [{"id": "pc", "type": "Computer", "is_active": True, "volume_percent": 18}]}
    c = SpotifyController(sp)
    c.duck(0.3)
    assert c.volume(step="down") == "Volume set to 45 percent"
    c.restore()
    sp.volume.assert_called_with(45, device_id="pc")


def test_set_volume_while_ducked(sp):
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 60}}
    c = SpotifyController(sp)
    c.duck(0.3)
    c.volume(level=40)
    c.restore()
    sp.volume.assert_called_with(40, device_id="pc")


def test_make_spotify_never_opens_browser_by_default(tmp_path, monkeypatch):
    from jarvis.tools import spotify as mod
    monkeypatch.setenv("SPOTIPY_CLIENT_ID", "id")
    monkeypatch.setenv("SPOTIPY_CLIENT_SECRET", "s")
    seen = {}

    class FakeOAuth:
        def __init__(self, **kw):
            seen.update(kw)

    monkeypatch.setattr(mod, "SpotifyOAuth", FakeOAuth)
    mod.make_spotify(tmp_path / "t.json")
    assert seen["open_browser"] is False


def test_make_auth_reads_spotify_env_names(tmp_path, monkeypatch):
    from jarvis.tools.spotify import make_auth
    monkeypatch.delenv("SPOTIPY_CLIENT_ID", raising=False)
    monkeypatch.delenv("SPOTIPY_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "my-id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "my-secret")
    auth = make_auth(tmp_path / "t.json")  # real SpotifyOAuth, no network
    assert auth.client_id == "my-id"
    assert auth.client_secret == "my-secret"
    assert auth.redirect_uri == "http://127.0.0.1:8888/callback"


SIGN_IN_LINE = "I couldn't sign in to Spotify, sir. Jarvis setup may need running again."


@pytest.mark.parametrize("error", [
    SpotifyOauthError("error: invalid_grant, error_description: Refresh token revoked",
                      error="invalid_grant", error_description="Refresh token revoked"),
    SpotifyOauthError("error: <html><body><h1>503 Service Unavailable</h1></body></html>, error_description: None",
                      error="<html><body><h1>503 Service Unavailable</h1></body></html>"),
])
def test_failed_token_refresh_is_a_plain_spoken_line(sp, error):
    # spotipy refreshes the token inside any call; its error is not a SpotifyException and carries raw OAuth text.
    sp.pause_playback.side_effect = error
    c = SpotifyController(sp)
    c.last_ok = True
    assert c.pause() == SIGN_IN_LINE  # must not raise
    assert c.last_ok is False


def test_any_other_failure_is_a_plain_spoken_line_too(sp):
    sp.pause_playback.side_effect = KeyError("expires_at")  # e.g. a half-written token file
    c = SpotifyController(sp)
    c.last_ok = True
    assert c.pause() == "Spotify returned an error"
    assert c.last_ok is False


def _real_auth_without_login(tmp_path, monkeypatch, **kwargs):
    """A real spotipy sign-in object with no token saved. Anything it tries to ask or send fails the test."""
    from jarvis.tools.spotify import make_auth
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "my-id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "my-secret")
    monkeypatch.setattr("builtins.input", lambda *a, **k: pytest.fail("asked for a sign-in at the console"))
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: pytest.fail("opened a browser"))
    monkeypatch.setattr("requests.sessions.Session.request", lambda *a, **k: pytest.fail("used the network"))
    return make_auth(tmp_path / "no_token.json", **kwargs)


def test_no_usable_login_never_prompts_at_the_console(tmp_path, monkeypatch):
    # The token file is gone or unreadable mid-session: spotipy would call input() and wait for ever.
    auth = _real_auth_without_login(tmp_path, monkeypatch)
    with pytest.raises(SpotifyOauthError):
        auth.get_access_token(as_dict=False)


def test_no_usable_login_is_a_plain_spoken_line(tmp_path, monkeypatch):
    import spotipy
    auth = _real_auth_without_login(tmp_path, monkeypatch)
    c = SpotifyController(spotipy.Spotify(auth_manager=auth, requests_timeout=5, retries=1))
    assert c.pause() == SIGN_IN_LINE
    assert c.last_ok is False


def test_setup_keeps_spotipys_own_sign_in(tmp_path, monkeypatch):
    from jarvis.tools import spotify as mod
    auth = _real_auth_without_login(tmp_path, monkeypatch, open_browser=True)
    assert auth.get_auth_response.__func__ is mod.SpotifyOAuth.get_auth_response


def test_token_refresh_has_a_timeout(tmp_path, monkeypatch):
    # The API client gives up after 5 s; the token refresh inside it must not wait for ever either.
    assert _real_auth_without_login(tmp_path, monkeypatch).requests_timeout is not None


def playlists_page(names, next_url=None):
    return {"items": [{"name": n, "uri": f"spotify:playlist:{i}"} for i, n in enumerate(names)], "next": next_url}


def test_scopes_allow_reading_my_playlists():
    from jarvis.tools.spotify import SCOPES
    assert "playlist-read-private" in SCOPES.split()
    assert "playlist-read-collaborative" in SCOPES.split()


@pytest.mark.parametrize("heard, expected", [
    ("Rock and Roll", "Rock and Roll"),
    ("rock and roll playlist", "Rock and Roll"),
    ("Revaslayer", "Rave Slayer"),
    ("chill", "Chill Evenings"),
])
def test_play_playlist_matches_my_playlists_loosely(sp, heard, expected):
    sp.current_user_playlists.return_value = playlists_page(["Rave Slayer", "Rock and Roll", "Chill Evenings"])
    msg = SpotifyController(sp).play_playlist(heard)
    uri = sp.start_playback.call_args.kwargs["context_uri"]
    names = {"spotify:playlist:0": "Rave Slayer", "spotify:playlist:1": "Rock and Roll",
             "spotify:playlist:2": "Chill Evenings"}
    assert names[uri] == expected
    assert msg == f"Playing your playlist {expected}"


@pytest.mark.parametrize("names, heard, expected", [
    (["Chill", "Chill Evenings"], "chill evening", "Chill Evenings"),  # not the first one that shares letters
    (["Chill", "Chill Evenings"], "chill", "Chill"),
    (["Mix", "Summer Mix 2024"], "summer mix", "Summer Mix 2024"),
    (["Summer Mix 2024", "Mix"], "mix", "Mix"),  # the exact name wins wherever it is in the library
    (["Gym", "Русский рок"], "русский рок", "Русский рок"),  # non-Latin letters count as letters
    (["Workout", "Öö"], "ÖÖ", "Öö"),
    (["Too", "Töö"], "töö", "Töö"),  # exact beats "the same without its accents"
    (["Workout", "Töö"], "too", "Töö"),  # heard through an English speech model
    (["Gym", "The Playlist"], "the playlist", "The Playlist"),  # a name made of filler words only
])
def test_play_playlist_prefers_the_exact_name_then_the_closest(sp, names, heard, expected):
    sp.current_user_playlists.return_value = playlists_page(names)
    msg = SpotifyController(sp).play_playlist(heard)
    assert msg == f"Playing your playlist {expected}"
    uri = f"spotify:playlist:{names.index(expected)}"
    sp.start_playback.assert_called_once_with(device_id="pc", context_uri=uri)


@pytest.mark.parametrize("names, heard", [
    (["Töö", "Gym"], "workout"),  # used to squash to 't', which is "in" workout
    (["T", "Gym"], "workout"),  # a short name inside what was heard is not a match
    (["Chill", "Gym"], "children's stories"),
])
def test_play_playlist_plays_nothing_when_no_name_is_close(sp, names, heard):
    sp.current_user_playlists.return_value = playlists_page(names)
    c = SpotifyController(sp)
    msg = c.play_playlist(heard)
    sp.start_playback.assert_not_called()
    assert c.last_ok is False
    assert msg.startswith(f"I couldn't find a playlist called {heard}.") and all(n in msg for n in names)


def test_name_score_orders_exact_then_same_letters_then_close():
    from jarvis.tools.spotify import PLAYLIST_MATCH_CUTOFF, _name_score
    exact = _name_score("rock and roll", "Rock and Roll")
    same_letters = _name_score("my rock and roll playlist", "Rock and Roll")
    close = _name_score("rock and rolls", "Rock and Roll")
    assert exact == 1.0 > same_letters > close >= PLAYLIST_MATCH_CUTOFF
    assert _name_score("workout", "Töö") < PLAYLIST_MATCH_CUTOFF
    assert _name_score("Русский рок", "Русский рок") == 1.0


def test_play_playlist_reads_every_page(sp):
    page1 = playlists_page(["A"], next_url="more")
    page2 = {"items": [{"name": "Gym Mix", "uri": "spotify:playlist:gym"}], "next": None}
    sp.current_user_playlists.return_value = page1
    sp.next.return_value = page2
    SpotifyController(sp).play_playlist("gym mix")
    assert sp.start_playback.call_args.kwargs["context_uri"] == "spotify:playlist:gym"


def test_play_playlist_not_found_lists_names(sp):
    sp.current_user_playlists.return_value = playlists_page(["Rave Slayer", "Rock and Roll"])
    msg = SpotifyController(sp).play_playlist("jazz brunch")
    sp.start_playback.assert_not_called()
    assert "jazz brunch" in msg and "Rave Slayer" in msg and "Rock and Roll" in msg


def test_second_duck_keeps_original_volume(sp):
    # A new turn (interrupt, game audio) ducks again: it must not save the ducked 18 as "the" volume.
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 60}}
    c = SpotifyController(sp)
    c.duck(0.3)
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 18}}
    c.duck(0.3)
    c.restore()
    sp.volume.assert_called_with(60, device_id="pc")


def test_duck_right_after_restore_ignores_stale_volume(sp):
    # Spotify reports the old (ducked) volume for a moment after a change.
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 60}}
    c = SpotifyController(sp)
    c.duck(0.3)
    c.restore()
    sp.current_playback.return_value = {"is_playing": True, "device": {"id": "pc", "volume_percent": 18}}
    c.duck(0.3)
    c.restore()
    sp.volume.assert_called_with(60, device_id="pc")


def _tracked_volume(sp, start=60, device="pc"):
    """Make the fake client behave like a device with a volume: returns the dict holding it and the setter."""
    state = {"vol": start}

    def set_volume(vol, device_id=None):
        state["vol"] = vol

    sp.current_playback.side_effect = lambda: {"is_playing": True,
                                               "device": {"id": device, "volume_percent": state["vol"]}}
    sp.volume.side_effect = set_volume
    return state, set_volume


@pytest.mark.parametrize("failure", [
    requests.exceptions.ReadTimeout("timed out"),
    SpotifyException(502, -1, "https://api.spotify.com/v1/me/player/volume:\n Bad gateway"),
    SpotifyException(429, -1, "/v1/me/player/volume:\n Max Retries"),
])
def test_failed_restore_is_made_good_after_the_next_turn(sp, failure):
    # One failed call must not leave the music at Jarvis's quiet volume for good (60 -> 18 -> 5 -> 18).
    state, set_volume = _tracked_volume(sp, start=60)
    c = SpotifyController(sp)
    c.duck(0.3)
    assert state["vol"] == 18
    sp.volume.side_effect = failure
    c.restore()  # must not raise
    assert state["vol"] == 18
    sp.volume.side_effect = set_volume  # Spotify answers again
    c.duck(0.3)  # the next turn
    c.restore()
    assert state["vol"] == 60


def test_volume_asked_for_after_a_failed_restore_works_from_the_real_volume(sp):
    state, set_volume = _tracked_volume(sp, start=60)
    sp.devices.side_effect = lambda: {"devices": [{"id": "pc", "type": "Computer", "is_active": True,
                                                   "volume_percent": state["vol"]}]}
    c = SpotifyController(sp)
    c.duck(0.3)
    sp.volume.side_effect = requests.exceptions.ReadTimeout("timed out")
    c.restore()
    sp.volume.side_effect = set_volume
    c.duck(0.3)
    assert c.volume(step="up") == "Volume set to 75 percent"  # from the real 60, not the quiet 18
    c.restore()
    assert state["vol"] == 75


def test_restore_refused_by_spotify_is_not_asked_again(sp):
    # A device that is gone or takes no volume commands will never say yes: holding on to its volume
    # would stop Jarvis ducking (and setting the volume on) whatever plays next.
    _tracked_volume(sp, start=60, device="phone")
    c = SpotifyController(sp)
    c.duck(0.3)
    sp.volume.side_effect = SpotifyException(
        404, -1, "https://api.spotify.com/v1/me/player/volume:\n Device not found")
    c.restore()
    state, _ = _tracked_volume(sp, start=40, device="pc")  # music now plays on the PC
    c.duck(0.5)
    assert state["vol"] == 20
    c.restore()
    assert state["vol"] == 40


def test_two_failed_restores_in_a_row_are_still_made_good(sp):
    state, set_volume = _tracked_volume(sp, start=60)
    c = SpotifyController(sp)
    c.duck(0.3)
    sp.volume.side_effect = requests.exceptions.ReadTimeout("timed out")
    c.restore()
    c.duck(0.3)
    c.restore()
    sp.volume.side_effect = set_volume
    c.duck(0.3)
    c.restore()
    assert state["vol"] == 60


def test_restore_that_fails_turn_after_turn_is_given_up(sp):
    # A device that never answers must not hold up ducking (and volume changes) elsewhere for ever.
    _tracked_volume(sp, start=60, device="tv")
    c = SpotifyController(sp)
    c.duck(0.3)
    sp.volume.side_effect = SpotifyException(502, -1, "https://api.spotify.com/v1/me/player/volume:\n Bad gateway")
    for _ in range(3):  # RESTORE_TRIES
        c.restore()
    state, _ = _tracked_volume(sp, start=40, device="pc")  # music now plays on the PC
    c.duck(0.5)
    assert state["vol"] == 20
    c.restore()
    assert state["vol"] == 40


def test_last_ok_reports_success(sp):
    c = SpotifyController(sp)
    c.pause()
    assert c.last_ok is True


@pytest.mark.parametrize("setup, action", [
    (lambda sp: setattr(sp.pause_playback, "side_effect", RESTRICTED), lambda c: c.pause()),
    (lambda sp: setattr(sp.devices, "return_value", {"devices": []}), lambda c: c.pause()),
    (lambda sp: setattr(sp.search, "return_value", {}), lambda c: c.play("zzz")),
    (lambda sp: setattr(sp.current_user_playlists, "return_value", playlists_page(["Rave Slayer"])),
     lambda c: c.play_playlist("jazz brunch")),
    (lambda sp: setattr(sp.current_user_saved_tracks, "return_value", {"items": []}), lambda c: c.play_liked()),
])
def test_last_ok_false_on_any_failure(sp, setup, action):
    setup(sp)
    c = SpotifyController(sp)
    c.last_ok = True
    action(c)
    assert c.last_ok is False


@pytest.mark.parametrize("saved", [{"items": []}, {"items": [{"track": None}]}, None])
def test_play_liked_without_liked_songs_says_so(sp, saved):
    # Nothing starts playing, so it must not count as a music action that worked (those are silent).
    sp.current_user_saved_tracks.return_value = saved
    c = SpotifyController(sp)
    assert c.play_liked() == "You don't have any liked songs yet."
    assert c.last_ok is False
    sp.start_playback.assert_not_called()


# --- interface: links and now-playing info -------------------------------------------

def test_play_sets_last_link(sp):
    sp.search.return_value = search_result("Daft Punk")
    ctl = SpotifyController(sp)
    ctl.play("daft punk")
    assert ctl.last_link == {"title": "Daft Punk", "url": "https://open.spotify.com/artist/dp", "kind": "spotify"}


def test_play_prefers_external_url(sp):
    res = search_result("Someone Else")
    res["tracks"]["items"][0]["external_urls"] = {"spotify": "https://open.spotify.com/track/real"}
    sp.search.return_value = res
    ctl = SpotifyController(sp)
    ctl.play("around the world")
    assert ctl.last_link["url"] == "https://open.spotify.com/track/real"
    assert ctl.last_link["title"] == "Around the World by Daft Punk"


def test_failed_play_clears_last_link(sp):
    ctl = SpotifyController(sp)
    sp.search.return_value = search_result("Daft Punk")
    ctl.play("daft punk")
    sp.search.return_value = {"tracks": {"items": []}, "artists": {"items": []},
                              "albums": {"items": []}, "playlists": {"items": []}}
    ctl.play("zzzz")
    assert ctl.last_link is None


def test_play_liked_link(sp):
    sp.current_user_saved_tracks.return_value = {"items": [{"track": {"uri": "spotify:track:1"}}]}
    ctl = SpotifyController(sp)
    ctl.play_liked()
    assert ctl.last_link["url"] == "https://open.spotify.com/collection/tracks"


def _playback(volume=60):
    return {"is_playing": True, "device": {"id": "pc", "volume_percent": volume},
            "item": {"name": "One More Time", "artists": [{"name": "Daft Punk"}],
                     "external_urls": {"spotify": "https://open.spotify.com/track/omt"},
                     "album": {"images": [{"url": "big", "width": 640}, {"url": "mid", "width": 300},
                                          {"url": "small", "width": 64}]}}}


def test_now_playing_info_shape_and_ducked_volume(sp):
    sp.current_playback.return_value = _playback(volume=60)
    ctl = SpotifyController(sp)
    ctl.duck(0.3)
    sp.current_playback.return_value = _playback(volume=18)
    assert ctl.now_playing_info() == {"title": "One More Time", "artist": "Daft Punk", "album_art": "small",
                                      "url": "https://open.spotify.com/track/omt", "is_playing": True,
                                      "volume": 60}


def test_now_playing_info_nothing_is_none_but_error_is_unknown(sp):
    sp.current_playback.return_value = None
    assert SpotifyController(sp).now_playing_info() is None
    sp.current_playback.return_value = {"is_playing": False, "item": None}
    assert SpotifyController(sp).now_playing_info() is None
    sp.current_playback.side_effect = RuntimeError("boom")
    assert SpotifyController(sp).now_playing_info() is UNKNOWN


@pytest.mark.parametrize("dropped", [requests.exceptions.ConnectionError("reset"),
                                     http.client.RemoteDisconnected("Remote end closed connection without response")])
def test_now_playing_info_retries_a_dropped_connection_once(sp, dropped):
    sp.current_playback.side_effect = [dropped, _playback()]
    assert SpotifyController(sp).now_playing_info()["title"] == "One More Time"
    assert sp.current_playback.call_count == 2


def test_now_playing_info_gives_up_after_one_retry(sp):
    sp.current_playback.side_effect = requests.exceptions.ConnectionError("down")
    assert SpotifyController(sp).now_playing_info() is UNKNOWN
    assert sp.current_playback.call_count == 2


@pytest.mark.parametrize("error", [SpotifyOauthError("no login", error="login_required"),
                                   SpotifyException(429, -1, "rate limited"),
                                   SpotifyException(401, -1, "expired"),
                                   requests.exceptions.ReadTimeout("slow")])
def test_now_playing_info_does_not_retry_other_errors(sp, error):
    sp.current_playback.side_effect = error
    assert SpotifyController(sp).now_playing_info() is UNKNOWN
    assert sp.current_playback.call_count == 1


def _blocking_playback(sp, volume=60):
    """current_playback whose FIRST call waits for `release`; later calls answer at once."""
    entered, release, calls = threading.Event(), threading.Event(), []

    def fake():
        calls.append(1)
        if len(calls) == 1:
            entered.set()
            assert release.wait(5)
        return _playback(volume)

    sp.current_playback.side_effect = fake
    return entered, release


def test_duck_is_not_held_up_by_a_poll_in_flight(sp):
    ctl = SpotifyController(sp)
    entered, release = _blocking_playback(sp)
    out = []
    poll = threading.Thread(target=lambda: out.append(ctl.now_playing_info()))
    poll.start()
    assert entered.wait(5)
    duck = threading.Thread(target=lambda: ctl.duck(0.3))
    duck.start()
    duck.join(2)
    stuck = duck.is_alive()
    release.set()
    poll.join(5)
    duck.join(5)
    assert not stuck
    sp.volume.assert_called_once_with(18, device_id="pc")


def test_poll_during_duck_then_restore_shows_and_leaves_the_real_volume(sp):
    sp.current_playback.return_value = _playback(60)
    ctl = SpotifyController(sp)
    ctl.duck(0.3)
    entered, release = _blocking_playback(sp, volume=18)  # the poll is told 18 (ducked)...
    out = []
    poll = threading.Thread(target=lambda: out.append(ctl.now_playing_info()))
    poll.start()
    assert entered.wait(5)
    ctl.restore()  # ...and the restore lands while it is still in flight
    release.set()
    poll.join(5)
    assert out[0]["volume"] == 60
    assert [c.args[0] for c in sp.volume.call_args_list] == [18, 60]
    assert ctl._ducked_from is None


def test_a_duck_waits_for_a_command_in_flight(sp):
    sp.current_playback.return_value = _playback(60)
    ctl = SpotifyController(sp)
    inside, release, order = threading.Event(), threading.Event(), []

    def slow_volume(level, device_id=None):
        order.append(level)
        if level == 40:
            inside.set()
            assert release.wait(5)

    sp.volume.side_effect = slow_volume
    cmd = threading.Thread(target=lambda: ctl.volume(level=40))
    cmd.start()
    assert inside.wait(5)
    duck = threading.Thread(target=lambda: ctl.duck(0.3))
    duck.start()
    duck.join(0.3)
    interleaved = not duck.is_alive()  # it must still be waiting its turn
    release.set()
    cmd.join(5)
    duck.join(5)
    assert not interleaved
    assert order == [40, 18]  # the duck lands after the command, not in the middle of it
    assert ctl._ducked_from == ("pc", 60)


# --- switching the playback device ---------------------------------------------------------------------

PC = {"id": "pc", "name": "Alex's PC", "type": "Computer", "is_active": False, "volume_percent": 50}
PHONE = {"id": "phone", "name": "Alex's iPhone", "type": "Smartphone", "is_active": False, "volume_percent": 50}
TV = {"id": "tv", "name": "Living Room TV", "type": "TV", "is_active": False, "volume_percent": 50}


def with_devices(sp, *devices, active=None, playing=True):
    sp.devices.return_value = {"devices": [{**d, "is_active": d["id"] == active} for d in devices]}
    sp.current_playback.return_value = {"is_playing": playing} if active else None


def test_listing_names_the_devices_and_marks_the_playing_one(sp):
    with_devices(sp, PC, PHONE, TV, active="pc")
    assert SpotifyController(sp).device(None) == \
        "Spotify can play on Alex's PC (playing now), Alex's iPhone and Living Room TV, sir."
    sp.transfer_playback.assert_not_called()


def test_listing_one_device(sp):
    with_devices(sp, PHONE)
    assert SpotifyController(sp).device(None) == "Spotify can play on Alex's iPhone, sir."


def test_listing_with_no_device(sp):
    sp.devices.return_value = {"devices": []}
    assert SpotifyController(sp).device(None) == NO_DEVICE_MSG


@pytest.mark.parametrize("said, device_id", [
    ("Living Room TV", "tv"), ("living room tv", "tv"), ("livingroom tv", "tv"),  # the name itself
    ("phone", "phone"), ("my phone", "phone"), ("the TV", "tv"), ("tv", "tv"),  # part of the name
    ("PC", "pc"), ("the computer", "pc"), ("my laptop", "pc"),  # the kind of device
])
def test_the_spoken_name_finds_its_device(sp, said, device_id):
    with_devices(sp, PC, PHONE, TV, active="other")
    assert SpotifyController(sp).device(said).startswith("Moved to ")
    assert sp.transfer_playback.call_args.args[0] == device_id


def test_a_kind_of_device_finds_it_when_no_name_has_the_word(sp):
    with_devices(sp, PC, {"id": "gal", "name": "Galaxy S9", "type": "Smartphone"}, active="pc")
    assert SpotifyController(sp).device("my phone") == "Moved to Galaxy S9, sir."
    assert sp.transfer_playback.call_args.args[0] == "gal"


def test_a_speaker_is_found_by_its_type(sp):
    with_devices(sp, PC, {"id": "sp", "name": "Kitchen Echo", "type": "Speaker"}, active="pc")
    assert SpotifyController(sp).device("the speaker") == "Moved to Kitchen Echo, sir."


def test_an_exact_name_beats_a_longer_one_containing_it(sp):
    with_devices(sp, {"id": "a", "name": "Den", "type": "Speaker"},
                 {"id": "b", "name": "Den TV", "type": "TV"}, active="b")
    assert SpotifyController(sp).device("den") == "Moved to Den, sir."


def test_transfer_keeps_playing_when_music_was_playing(sp):
    with_devices(sp, PC, TV, active="pc", playing=True)
    assert SpotifyController(sp).device("tv") == "Moved to Living Room TV, sir."
    sp.transfer_playback.assert_called_once_with("tv", force_play=True)


def test_transfer_stays_paused_when_music_was_paused(sp):
    with_devices(sp, PC, TV, active="pc", playing=False)
    SpotifyController(sp).device("tv")
    sp.transfer_playback.assert_called_once_with("tv", force_play=False)


def test_nothing_playing_at_all_does_not_force_play(sp):
    with_devices(sp, PC, TV)
    sp.current_playback.return_value = None
    SpotifyController(sp).device("tv")
    sp.transfer_playback.assert_called_once_with("tv", force_play=False)


def test_a_transfer_is_a_success_and_a_listing_or_miss_is_not_a_move(sp):
    with_devices(sp, PC, TV, active="pc")
    c = SpotifyController(sp)
    c.device("tv")
    assert c.last_ok is True and c.last_moved is True
    c.device(None)
    assert c.last_moved is False
    c.device("fridge")
    assert c.last_moved is False and c.last_ok is False


def test_already_the_active_device_says_so_and_moves_nothing(sp):
    with_devices(sp, PC, TV, active="tv")
    c = SpotifyController(sp)
    assert c.device("tv") == "Spotify is already playing on Living Room TV, sir."
    sp.transfer_playback.assert_not_called()
    assert c.last_moved is False


def test_several_equal_matches_are_named_not_guessed(sp):
    with_devices(sp, PC, PHONE, {"id": "p2", "name": "Anna's iPhone", "type": "Smartphone"}, active="pc")
    c = SpotifyController(sp)
    assert c.device("iphone") == "Which one, sir: Alex's iPhone or Anna's iPhone?"
    sp.transfer_playback.assert_not_called()
    assert c.last_ok is False


def test_three_equal_matches_are_listed(sp):
    with_devices(sp, {"id": "1", "name": "Den TV", "type": "TV"}, {"id": "2", "name": "Hall TV", "type": "TV"},
                 {"id": "3", "name": "Loft TV", "type": "TV"})
    assert SpotifyController(sp).device("tv") == "Which one, sir: Den TV, Hall TV or Loft TV?"


def test_no_match_names_what_is_available(sp):
    with_devices(sp, PC, PHONE, active="pc")
    c = SpotifyController(sp)
    assert c.device("fridge") == "I can't find a device like that, sir. Spotify can play on Alex's PC and Alex's iPhone."
    sp.transfer_playback.assert_not_called()


def test_a_transfer_with_no_device_open_says_so(sp):
    sp.devices.return_value = {"devices": []}
    assert SpotifyController(sp).device("tv") == NO_DEVICE_MSG


def test_the_choice_sticks_for_later_calls(sp):
    with_devices(sp, PC, PHONE, TV, active="pc")
    c = SpotifyController(sp)
    c.device("tv")
    sp.devices.return_value = {"devices": [{**d, "is_active": False} for d in (PC, PHONE, TV)]}  # Spotify went idle
    c.pause()
    sp.pause_playback.assert_called_once_with(device_id="tv")
    c.next()
    sp.next_track.assert_called_once_with(device_id="tv")
    c.volume(level=30)
    assert sp.volume.call_args.kwargs["device_id"] == "tv"
    sp.search.return_value = search_result()
    c.play("daft punk")
    assert sp.start_playback.call_args.kwargs["device_id"] == "tv"


def test_the_choice_beats_the_active_device(sp):
    with_devices(sp, PC, TV, active="pc")
    c = SpotifyController(sp)
    c.device("tv")
    c.pause()  # the fake still says the PC is active
    sp.pause_playback.assert_called_once_with(device_id="tv")


def test_a_device_that_has_gone_falls_back_to_the_usual_logic(sp):
    with_devices(sp, PC, TV, active="pc")
    c = SpotifyController(sp)
    c.device("tv")
    with_devices(sp, PC, active="pc")
    c.pause()
    sp.pause_playback.assert_called_once_with(device_id="pc")


def test_no_active_no_remembered_no_computer_is_a_spoken_miss_not_a_guess(sp):
    with_devices(sp, PHONE, TV)
    c = SpotifyController(sp)
    sp.search.return_value = search_result()
    assert c.play("daft punk") == \
        "Spotify isn't open on the PC, sir. I can play on Alex's iPhone or Living Room TV: say which."
    sp.start_playback.assert_not_called()
    assert c.last_ok is False
    assert c.pause().startswith("Spotify isn't open on the PC, sir.")
    sp.pause_playback.assert_not_called()


def test_the_miss_with_one_device_just_names_it(sp):
    with_devices(sp, PHONE)
    assert SpotifyController(sp).resume() == "Spotify isn't open on the PC, sir. I can play on Alex's iPhone."
    sp.start_playback.assert_not_called()


def test_a_failed_transfer_is_a_spoken_line(sp):
    with_devices(sp, PC, TV, active="pc")
    sp.transfer_playback.side_effect = SpotifyException(403, -1, "https://api/x:\nPlayer command failed: Restriction violated")
    c = SpotifyController(sp)
    assert c.device("tv") == "Spotify won't allow that right now"
    assert c.last_ok is False and c.last_moved is False
    sp.transfer_playback.side_effect = SpotifyException(403, -1, "https://api/x:\nPremium required")
    assert c.device("tv") == "Spotify said no: Premium required"
    sp.transfer_playback.side_effect = requests.exceptions.ConnectionError("down")
    assert c.device("tv") == "I couldn't reach Spotify, sir."
    sp.devices.side_effect = requests.exceptions.ConnectionError("down")
    assert c.device(None) == "I couldn't reach Spotify, sir."


def test_a_failed_transfer_does_not_stick(sp):
    with_devices(sp, PC, TV, active="pc")
    sp.transfer_playback.side_effect = SpotifyException(404, -1, "https://api/x:\nDevice not found")
    c = SpotifyController(sp)
    c.device("tv")
    c.pause()
    sp.pause_playback.assert_called_once_with(device_id="pc")
