import json

from jarvis import games
from jarvis.config import Config


def test_steam_libraries_come_from_libraryfolders_vdf(tmp_path):
    steam = tmp_path / "Steam"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t\t"label"\t\t""\n\t}\n'
        '\t"1"\n\t{\n\t\t"path"\t\t"E:\\\\Games\\\\Steam"\n\t}\n}\n', encoding="utf-8")
    found = games.steam_folders(steam)
    assert str(steam / "steamapps" / "common") in found
    assert "D:\\SteamLibrary\\steamapps\\common" in found
    assert "E:\\Games\\Steam\\steamapps\\common" in found


def test_steam_missing_or_broken_never_raises(tmp_path):
    assert games.steam_folders(tmp_path / "nope") == [str(tmp_path / "nope" / "steamapps" / "common")]
    steam = tmp_path / "s"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_bytes(b"\xff\xfe garbage {{{")
    assert games.steam_folders(steam)


def test_epic_install_locations(tmp_path):
    (tmp_path / "a.item").write_text(json.dumps({"InstallLocation": "D:\\Epic\\Fortnite"}))
    (tmp_path / "b.item").write_text("not json")
    (tmp_path / "c.item").write_text(json.dumps({"Other": 1}))
    assert games.epic_folders(tmp_path) == ["D:\\Epic\\Fortnite"]
    assert games.epic_folders(tmp_path / "missing") == []


def test_gog_paths_from_registry_reader():
    assert games.gog_folders(lambda: ["D:\\GOG\\Witcher 3", ""]) == ["D:\\GOG\\Witcher 3"]

    def boom():
        raise OSError("no registry")
    assert games.gog_folders(boom) == []


def test_game_inside_a_library_folder_counts_case_insensitively():
    folders = ["D:\\SteamLibrary\\steamapps\\common"]
    assert games.game_name("d:\\steamlibrary\\STEAMAPPS\\common\\Cyberpunk 2077\\bin\\x64\\Cyberpunk2077.exe",
                           folders, []) == "Cyberpunk2077.exe"
    assert games.game_name("D:/SteamLibrary/steamapps/common/G/g.exe", folders, []) == "g.exe"
    assert games.game_name("C:\\Windows\\notepad.exe", folders, []) is None
    assert games.game_name("D:\\SteamLibrary\\steamapps\\commonfoo\\x.exe", folders, []) is None


def test_listed_exe_names_count_anywhere():
    assert games.game_name("C:\\Odd\\Cyberpunk2077.exe", [], ["cyberpunk2077.EXE"]) == "Cyberpunk2077.exe"


def test_launchers_helpers_and_redistributables_are_ignored():
    folders = ["D:\\Lib\\common"]
    for exe in ["steam.exe", "steamwebhelper.exe", "EpicGamesLauncher.exe", "EpicWebHelper.exe",
                "GalaxyClient.exe", "GalaxyClient Helper.exe", "UnityCrashHandler64.exe", "CrashReportClient.exe",
                "vc_redist.x64.exe", "DXSETUP.exe", "GameSetup.exe", "EasyAntiCheat_EOS.exe", "BEService.exe"]:
        assert games.game_name(f"D:\\Lib\\common\\G\\{exe}", folders, [exe]) is None, exe
    assert games.game_name("D:\\Lib\\common\\Steamworks Shared\\x.exe", folders, []) is None
    assert games.game_name("D:\\Lib\\common\\G\\_CommonRedist\\DirectX\\x.exe", folders, []) is None


def test_running_titles_lists_each_game_once():
    paths = ["C:\\Windows\\a.exe", "D:\\L\\common\\G\\g.exe", "D:\\L\\common\\G\\g.exe"]
    assert games.running_titles(paths, ["D:\\L\\common\\G"], []) == ["G"]


def test_folders_are_read_once_and_refreshed_every_ten_minutes():
    now, reads = [0.0], []
    folders = games.GameFolders(lambda: reads.append(1) or ["X"], clock=lambda: now[0])
    assert folders.get() == ["X"] and folders.get() == ["X"]
    assert len(reads) == 1
    now[0] = 601
    folders.get()
    assert len(reads) == 2


def test_folder_reader_failure_keeps_the_old_list():
    state = {"ok": True}

    def read():
        if state["ok"]:
            return ["X"]
        raise RuntimeError

    now = [0.0]
    folders = games.GameFolders(read, clock=lambda: now[0])
    folders.get()
    state["ok"], now[0] = False, 1000
    assert folders.get() == ["X"]


class World:
    """A fake PC: the running games, the brain, the clock."""

    def __init__(self, mode="local", enabled=True):
        self.running, self.mode, self.now, self.enabled = [], mode, [0.0], enabled
        self.switches = []
        self.gm = games.GameMode(lambda: self.running, lambda: self.mode, self.switch,
                                 enabled=lambda: self.enabled, clock=lambda: self.now[0])

    def switch(self, mode):
        self.switches.append(mode)
        self.mode = mode

    def tick(self, advance=10):
        self.now[0] += advance
        self.gm.tick()


def test_game_starting_switches_local_to_claude_and_back_after_30s():
    w = World()
    w.tick()
    assert w.switches == []
    w.running = ["g.exe"]
    w.tick()
    assert w.switches == ["api"]
    w.tick()
    assert w.switches == ["api"]
    w.running = []
    w.tick(10), w.tick(10), w.tick(10)
    assert w.switches == ["api"]  # not yet 30 s
    w.tick(10)
    assert w.switches == ["api", "local"]
    w.tick(100)
    assert w.switches == ["api", "local"]


def test_a_game_back_within_30s_cancels_the_return():
    w = World()
    w.running = ["g.exe"]
    w.tick()
    w.running = []
    w.tick(20)
    w.running = ["g.exe"]
    w.tick(5)
    w.running = []
    w.tick(20)
    assert w.switches == ["api"]
    w.tick(30)
    assert w.switches == ["api", "local"]


def test_already_claude_means_nothing_to_remember():
    w = World(mode="api")
    w.running = ["g.exe"]
    w.tick()
    w.running = []
    w.tick(10)
    w.tick(60)
    assert w.switches == []


def test_owner_switching_during_the_game_ends_game_mode_for_that_game():
    w = World()
    w.running = ["g.exe"]
    w.tick()
    w.gm.owner_switched()  # "go local" spoken or from the drawer
    w.mode = "local"
    w.running = []
    w.tick(10)
    w.tick(60)
    assert w.switches == ["api"]


def test_owner_switch_to_claude_while_already_on_claude_also_forgets():
    w = World()
    w.running = ["g.exe"]
    w.tick()
    w.gm.owner_switched()
    w.running = []
    w.tick(10)
    w.tick(60)
    assert w.switches == ["api"]


def test_a_new_game_after_the_owner_switched_is_handled_again():
    w = World()
    w.running = ["g.exe"]
    w.tick()
    w.gm.owner_switched()
    w.mode = "local"
    w.tick()  # still in the same game: leave it alone
    assert w.switches == ["api"]
    w.running = []
    w.tick(10)
    w.tick(60)
    w.running = ["h.exe"]
    w.tick()
    assert w.switches == ["api", "api"]


def test_disabled_does_nothing_and_a_pending_return_still_happens():
    w = World(enabled=False)
    w.running = ["g.exe"]
    w.tick()
    assert w.switches == []
    w.enabled = True
    w.tick()
    w.enabled = False
    w.running = []
    w.tick(10)
    w.tick(60)
    assert w.switches == ["api", "local"]


def test_a_failing_switch_or_listing_never_raises():
    w = World()
    w.gm.running = lambda: (_ for _ in ()).throw(OSError("no"))
    w.tick()
    w.gm.running = lambda: ["g.exe"]

    def bad(mode):
        raise RuntimeError("x")
    w.gm.switch = bad
    w.tick()


def test_game_processes_config_validated():
    assert Config().game_mode is True and Config().game_processes == []
    assert Config(game_processes=["A.exe"]).game_processes == ["A.exe"]
    import pytest
    for bad in ("A.exe", [1], [""], ["a\\b.exe"]):
        with pytest.raises(ValueError):
            Config(game_processes=bad)
    with pytest.raises(ValueError):
        Config(game_mode="yes")


def test_tools_installed_through_steam_are_not_games_unless_listed():
    # Blender, Wallpaper Engine and SteamVR live in steamapps\common too; opening Blender must not end local mode.
    folders = [r"C:\Steam\steamapps\common"]
    for path in [r"C:\Steam\steamapps\common\Blender\blender.exe",
                 r"C:\Steam\steamapps\common\Blender\blender-launcher.exe",
                 r"C:\Steam\steamapps\common\wallpaper_engine\wallpaper64.exe",
                 r"C:\Steam\steamapps\common\SteamVR\bin\win64\vrserver.exe"]:
        assert games.game_name(path, folders, []) is None, path
    blender = r"C:\Steam\steamapps\common\Blender\blender.exe"
    assert games.game_name(blender, folders, ["blender.exe"]) == "blender.exe"  # the owner's list wins
    assert games.game_name(r"C:\Steam\steamapps\common\Cyberpunk 2077\bin\x64\Cyberpunk2077.exe",
                           folders, []) == "Cyberpunk2077.exe"


def test_the_watcher_thread_can_be_stopped():
    mode = games.GameMode(lambda: [], lambda: "local", lambda m: None)
    thread = mode.start(every_s=0.01)
    assert thread.is_alive()
    mode.stop()
    thread.join(2)
    assert not thread.is_alive()


# --- protected games (BattlEye, EasyAntiCheat) and titles: 2026-12-09 ------------------------------
def test_folder_programs_finds_exes_in_steam_games_and_plain_folders(tmp_path):
    lib = tmp_path / "SteamLibrary" / "steamapps" / "common"
    (lib / "War Thunder" / "win64").mkdir(parents=True)
    (lib / "War Thunder" / "win64" / "aces.exe").write_bytes(b"")
    (lib / "War Thunder" / "launcher.exe").write_bytes(b"")
    epic = tmp_path / "Epic" / "Fortnite"
    (epic / "FortniteGame" / "Binaries" / "Win64").mkdir(parents=True)
    (epic / "FortniteGame" / "Binaries" / "Win64" / "FortniteClient.exe").write_bytes(b"")
    deep = lib / "War Thunder" / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "toodeep.exe").write_bytes(b"")
    found = games.folder_programs([str(lib), str(epic), str(tmp_path / "missing")])
    assert found["aces.exe"] == "War Thunder" and found["launcher.exe"] == "War Thunder"
    assert found["fortniteclient.exe"] == "Fortnite"
    assert "toodeep.exe" not in found


def test_a_protected_game_counts_by_its_bare_name():
    # live 2026-12-09: BattlEye hides aces.exe's path, so Windows gave only the name and game mode never saw it
    programs = {"aces.exe": "War Thunder", "crashpad_handler.exe": "War Thunder", "launcher.exe": "War Thunder"}
    assert games.running_titles(["aces.exe", "notepad.exe", "crashpad_handler.exe"], [], [], programs) == [
        "War Thunder"]


def test_game_titles_come_from_the_folder():
    lib = r"E:\SteamLibrary\steamapps\common"
    assert games.running_titles([lib + r"\War Thunder\win64\aces.exe"], [lib], []) == ["War Thunder"]
    assert games.running_titles([r"D:\Games\Hades\Hades.exe"], [r"D:\Games\Hades"], []) == ["Hades"]
    assert games.running_titles(["mygame.exe"], [], ["mygame.exe"]) == ["mygame"]


def test_game_folders_refresh_programs_with_the_folders(tmp_path):
    lib = tmp_path / "steamapps" / "common"
    (lib / "Hades").mkdir(parents=True)
    (lib / "Hades" / "Hades.exe").write_bytes(b"")
    now = [0.0]
    gf = games.GameFolders(read=lambda: [str(lib)], clock=lambda: now[0], refresh_s=600)
    assert gf.programs() == {"hades.exe": "Hades"}
    (lib / "Hades" / "Hades2.exe").write_bytes(b"")
    assert "hades2.exe" not in gf.programs()  # not re-read before ten minutes
    now[0] = 601
    assert "hades2.exe" in gf.programs()


def test_game_mode_says_what_is_playing():
    running = [["War Thunder"]]
    mode = games.GameMode(lambda: running[0], lambda: "api", lambda m: None)
    mode.tick()
    assert mode.playing() == "War Thunder"
    running[0] = []
    mode.tick()
    assert mode.playing() is None


# --- final review fixes, 2026-12-09 ------------------------------------------------------------------
def test_asking_what_is_playing_never_waits_for_the_folder_scan():
    import threading
    scanning, release = threading.Event(), threading.Event()

    def slow_running():
        scanning.set()
        release.wait(5)  # the folder scan of a big Steam library
        return ["War Thunder"]
    mode = games.GameMode(slow_running, lambda: "api", lambda m: None)
    worker = threading.Thread(target=mode.tick)
    worker.start()
    assert scanning.wait(2)
    answered = []
    asker = threading.Thread(target=lambda: (answered.append(mode.playing()), mode.owner_switched()))
    asker.start()
    asker.join(1)
    release.set()
    worker.join(2)
    assert answered == [None]  # answered at once, while the scan was still running


def test_two_games_with_the_same_exe_name_keep_their_own_titles():
    lib = r"E:\SteamLibrary\steamapps\common"
    programs = {"game.exe": "Alpha"}  # the first game scanned with that name
    assert games.running_titles([lib + r"\Zeta\game.exe"], [lib], [], programs) == ["Zeta"]
    assert games.running_titles(["game.exe"], [lib], [], programs) == ["Alpha"]  # bare: the map is all we have


def test_turning_game_mode_off_forgets_the_game():
    on = [True]
    mode = games.GameMode(lambda: ["Hades"], lambda: "api", lambda m: None, enabled=lambda: on[0])
    mode.tick()
    assert mode.playing() == "Hades"
    on[0] = False
    mode.tick()
    assert mode.playing() is None


def test_a_local_private_chat_is_never_moved_to_claude_by_a_game():
    w = World()
    private = [True]
    w.gm.hold = lambda: private[0]
    w.running = ["Hades"]
    w.tick()
    assert w.switches == [] and w.gm.playing() == "Hades"  # stays on this PC while the private chat is open
    private[0] = False
    w.tick()
    assert w.switches == ["api"]


def test_game_mode_as_it_is_wired_asks_the_chat_store_about_a_private_chat(tmp_path):
    from types import SimpleNamespace

    from jarvis import assistant
    from jarvis.chats import Chats
    from jarvis.config import Config
    chats, switched = Chats(tmp_path), []
    chats.start_private()
    service = SimpleNamespace(config=Config(home_city="Tallinn", brain_mode="local", data_dir=tmp_path), chats=chats,
                              brain=None, switch_brain=lambda m, temporary: switched.append(m))
    mode = assistant.watch_games(service, running=lambda: ["Hades"], every_s=60)
    mode.stop()
    mode.tick()
    assert switched == []
    chats.end_private()
    mode.tick()
    assert switched == ["api"]
