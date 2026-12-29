from pathlib import Path

import pytest

from jarvis.config import Config, load_config, save_home_city


def test_defaults_when_file_missing(tmp_path: Path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.audio_mode == "headset"
    assert cfg.home_city is None
    assert cfg.tts_voice == "bm_daniel"
    assert cfg.model_default == "claude-haiku-5-5"
    assert cfg.model_smart == "claude-sonnet-5-5"
    assert cfg.duck_ratio == 0.3


def test_overrides_from_toml(tmp_path: Path):
    p = tmp_path / "config.toml"
    p.write_text('audio_mode = "speakers"\nstt_device = "cpu"\nhome_city = "Tartu"\n', encoding="utf-8")
    cfg = load_config(p)
    assert cfg.audio_mode == "speakers"
    assert cfg.stt_device == "cpu"
    assert cfg.home_city == "Tartu"


def test_invalid_audio_mode_raises(tmp_path: Path):
    p = tmp_path / "config.toml"
    p.write_text('audio_mode = "loud"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)


def test_save_home_city_roundtrip(tmp_path: Path):
    p = tmp_path / "config.toml"
    save_home_city(p, "Tallinn")
    assert load_config(p).home_city == "Tallinn"
    p.write_text('audio_mode = "speakers"\nhome_city = "Old"\n', encoding="utf-8")
    save_home_city(p, 'Pärnu "Beach"')
    cfg = load_config(p)
    assert cfg.home_city == 'Pärnu "Beach"'
    assert cfg.audio_mode == "speakers"


def test_config_is_frozen():
    with pytest.raises(Exception):
        Config().audio_mode = "speakers"  # type: ignore[misc]


from jarvis.config import save_settings, validate_settings  # noqa: E402


def test_new_keys_defaults():
    c = Config()
    assert c.web_port == 8765 and c.open_window is True


def test_validate_settings_applies():
    c = validate_settings(Config(), {"tts_voice": "bm_george", "wake_threshold": 0.7, "units": "imperial"})
    assert (c.tts_voice, c.wake_threshold, c.units) == ("bm_george", 0.7, "imperial")


@pytest.mark.parametrize("changes", [{"tts_voice": "am_adam"}, {"wake_threshold": 0.99}, {"home_city": "  "},
                                     {"units": "kelvin"}, {"audio_mode": "loud"}, {"model_default": "x"},
                                     {"wake_threshold": "high"}])
def test_validate_settings_rejects(changes):
    with pytest.raises(ValueError):
        validate_settings(Config(), changes)


def test_save_settings_keeps_other_lines(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('# my comment\nhome_city = "Tartu"\nunits = "metric"\n', encoding="utf-8", newline="\n")
    save_settings(p, {"units": "imperial", "wake_threshold": 0.6})
    text = p.read_text(encoding="utf-8")
    assert "# my comment" in text and 'home_city = "Tartu"' in text
    assert load_config(p).units == "imperial" and load_config(p).wake_threshold == 0.6


def test_local_mode_defaults():
    c = Config()
    assert (c.brain_mode, c.local_model, c.ollama_url) == ("api", "qwen3:14b", "http://127.0.0.1:11434")


def test_validate_local_settings():
    hf = "hf.co/mradermacher/Llama-3.1-EstLLM-8B-Instruct-1125-GGUF:Q4_K_M"
    c = validate_settings(Config(), {"brain_mode": "local", "local_model": f"  {hf} "})
    assert (c.brain_mode, c.local_model) == ("local", hf)
    assert validate_settings(Config(), {"local_model": "qwen3"}).local_model == "qwen3"


@pytest.mark.parametrize("changes", [{"brain_mode": "cloud"}, {"brain_mode": None}, {"local_model": ""},
                                     {"local_model": "   "}, {"local_model": "qwen3 14b"},
                                     {"local_model": "x;rm -rf"}, {"local_model": 5},
                                     {"ollama_url": "http://example.com"}])
def test_validate_local_settings_rejects(changes):
    with pytest.raises(ValueError):
        validate_settings(Config(), changes)


def test_brain_mode_saved_and_loaded(tmp_path):
    p = tmp_path / "config.toml"
    save_settings(p, {"brain_mode": "local", "local_model": "mistral-small:24b"})
    c = load_config(p)
    assert (c.brain_mode, c.local_model) == ("local", "mistral-small:24b")
    p.write_text('brain_mode = "cloud"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)



def test_local_vision_model():
    assert Config().local_vision_model == "qwen2.5vl:7b"
    assert Config(local_vision_model="llava:13b").local_vision_model == "llava:13b"
    with pytest.raises(ValueError, match="vision model"):
        Config(local_vision_model="qwen 2.5")


def test_local_vision_model_from_the_file(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('local_vision_model = "gemma3:12b"\n', encoding="utf-8")
    assert load_config(p).local_vision_model == "gemma3:12b"


def test_morning_briefing_setting(tmp_path):
    assert Config().morning_briefing is True
    assert validate_settings(Config(), {"morning_briefing": False}).morning_briefing is False
    for bad in ("no", 0, None):
        with pytest.raises(ValueError, match="Morning briefing"):
            validate_settings(Config(), {"morning_briefing": bad})
    p = tmp_path / "config.toml"
    save_settings(p, {"morning_briefing": False})
    assert load_config(p).morning_briefing is False


def test_phone_reminders_setting(tmp_path):
    assert Config().phone_reminders == "away"
    for good in ("away", "always", "off"):
        assert validate_settings(Config(), {"phone_reminders": good}).phone_reminders == good
    for bad in ("sometimes", True, None, 5):
        with pytest.raises(ValueError, match="Phone reminders"):
            validate_settings(Config(), {"phone_reminders": bad})
    with pytest.raises(ValueError, match="Phone reminders"):
        Config(phone_reminders="nope")
    p = tmp_path / "config.toml"
    save_settings(p, {"phone_reminders": "always"})
    assert load_config(p).phone_reminders == "always"


def test_mic_gain_defaults_to_no_boost():
    assert Config().mic_gain == 1.0


def test_mic_gain_loads_from_the_file(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("mic_gain = 8\n")
    assert load_config(p).mic_gain == 8


@pytest.mark.parametrize("gain", [0, 0.5, 21, "loud", True])
def test_mic_gain_must_be_between_1_and_20(gain):
    with pytest.raises(ValueError, match="Mic gain"):
        Config(mic_gain=gain)


# --- saving never harms the file ----------------------------------------------------------------
def test_a_value_that_cant_be_written_leaves_the_file_as_it_was(tmp_path):
    p = tmp_path / "config.toml"
    before = 'mic_gain = 8\nbrain_mode = "local"\n'
    p.write_text(before, encoding="utf-8", newline="\n")
    with pytest.raises(ValueError):
        save_settings(p, {"home_city": "Tartu\ud83d"})  # half an emoji, from a bad paste
    assert p.read_bytes() == before.encode()


@pytest.mark.parametrize("changes", [{"brain_mode": "cloud"}, {"home_city": None}])
def test_a_save_that_would_not_load_is_refused(tmp_path, changes):
    p = tmp_path / "config.toml"
    before = '# mine\nhome_city = "Tartu"\n'
    p.write_text(before, encoding="utf-8", newline="\n")
    with pytest.raises(ValueError):
        save_settings(p, changes)
    assert p.read_bytes() == before.encode()


def test_a_city_with_a_delete_character_still_loads(tmp_path):
    p = tmp_path / "config.toml"
    save_settings(p, {"home_city": "Tar\x7ftu"})
    assert load_config(p).home_city == "Tar\x7ftu"


def test_a_failed_save_keeps_the_old_file(tmp_path, monkeypatch):
    p = tmp_path / "config.toml"
    before = 'home_city = "Tartu"\n'
    p.write_text(before, encoding="utf-8", newline="\n")

    def fail(src, dst):
        raise OSError("disk trouble")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(OSError):
        save_settings(p, {"home_city": "Tallinn"})
    assert p.read_bytes() == before.encode()


# --- a file an editor saved its own way -----------------------------------------------------------
BOM = b"\xef\xbb\xbf"  # Notepad and PowerShell 5.1 put this byte order mark first


def test_a_file_with_a_byte_order_mark_loads(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes(BOM + b'home_city = "Tartu"\nmic_gain = 8\n')
    c = load_config(p)
    assert (c.home_city, c.mic_gain) == ("Tartu", 8)


def test_settings_can_be_saved_to_a_file_with_a_byte_order_mark(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes(BOM + b'home_city = "Tartu"\nmic_gain = 8\n')
    save_settings(p, {"home_city": "Tallinn"})
    c = load_config(p)
    assert (c.home_city, c.mic_gain) == ("Tallinn", 8)


@pytest.mark.parametrize("content", [
    'home_city = "Pärnu"\n'.encode("cp1257"),  # saved as ANSI
    'home_city = "Tartu"\n'.encode("utf-16"),  # PowerShell 5.1's ">"
    b'brain_mode = "loc',  # cut short
    b"\x00" * 16,  # what a power cut can leave
])
def test_a_file_that_cant_be_read_says_which_file(tmp_path, content):
    p = tmp_path / "config.toml"
    p.write_bytes(content)
    with pytest.raises(ValueError, match="config.toml"):
        load_config(p)


def test_a_save_is_on_the_disk_before_it_replaces_the_file(tmp_path, monkeypatch):
    import os
    calls, fsync, replace = [], os.fsync, os.replace

    def synced(fd):
        calls.append(("fsync", os.fstat(fd).st_size))  # the size by then: everything was flushed first
        fsync(fd)

    def replaced(src, dst):
        calls.append(("replace", os.path.basename(dst)))
        replace(src, dst)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", replaced)
    p = tmp_path / "config.toml"
    save_settings(p, {"home_city": "Tallinn"})
    assert calls == [("fsync", p.stat().st_size), ("replace", "config.toml")]
    assert load_config(p).home_city == "Tallinn"


# --- the llama.cpp engine for local mode ----------------------------------------------------------
OWNER_ARGS = ("-hf unsloth/Qwen4-35B-A3B-GGUF:UD-Q3_K_XL --load-mode mmap --lazy-mode on --temp 1.0 --top-p 0.95 "
              "--top-k 20 --min-p 0.0 --parallel 1 -c 32768")


def test_llama_defaults_leave_ollama_alone():
    c = Config()
    assert (c.local_engine, c.llama_server, c.llama_args, c.llama_url) == ("ollama", "", "", "http://127.0.0.1:8081")


def test_llama_settings_from_the_file(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('local_engine = "llama"\nllama_server = \'C:\\llama\\llama-server.exe\'\n'
                 f'llama_args = "{OWNER_ARGS}"\n', encoding="utf-8")
    c = load_config(p)
    assert (c.local_engine, c.llama_server, c.llama_args) == ("llama", r"C:\llama\llama-server.exe", OWNER_ARGS)


@pytest.mark.parametrize("kwargs", [
    {"local_engine": "vllm"}, {"local_engine": None},
    {"local_engine": "llama"},                                                  # no llama_server
    {"local_engine": "llama", "llama_server": "   "},
    {"llama_server": 5}, {"llama_args": 5},
    {"llama_url": "http://example.com:8081"}, {"llama_url": "https://127.0.0.1:8081"},
    {"llama_url": "http://127.0.0.1"}, {"llama_url": "http://192.168.1.5:8081"}, {"llama_url": 5},
    {"llama_mmproj": 5}, {"llama_args": "--mmproj C:/m/p.gguf -c 4096"}, {"llama_args": "-mm p.gguf"},
    {"llama_args": "--mmproj=p.gguf"},
    {"llama_args": "-c 4096 --port 9000"}, {"llama_args": "--host 0.0.0.0"}, {"llama_args": "--port=9000"},
])
def test_llama_settings_rejected(kwargs):
    with pytest.raises(ValueError):
        Config(**kwargs)


def test_llama_host_port_message_says_jarvis_adds_them():
    with pytest.raises(ValueError, match="Jarvis adds"):
        Config(llama_args="--port 9000")


def test_llama_url_may_be_localhost():
    assert Config(llama_url="http://localhost:9090").llama_url == "http://localhost:9090"


def test_llama_settings_are_file_only():
    for key in ("local_engine", "llama_server", "llama_args", "llama_url", "llama_mmproj"):
        with pytest.raises(ValueError, match="can't be changed here"):
            validate_settings(Config(), {key: "llama"})


def test_tts_device_defaults_to_cpu_and_is_validated(tmp_path):
    # The venv has the CPU build of PyTorch (live check 2026-12-07): "cuda" would only warn and fall back.
    assert Config().tts_device == "cpu"
    assert Config(tts_device="cuda").tts_device == "cuda"
    assert Config(tts_device="cpu").tts_device == "cpu"
    with pytest.raises(ValueError, match="tts_device"):
        Config(tts_device="gpu")


def test_stt_device_for_follows_brain_mode():
    assert Config(stt_device="cuda").stt_device_for("local") == "cuda"  # "" = same as stt_device
    assert Config(stt_device="cuda", stt_device_local="cpu").stt_device_for("local") == "cpu"
    assert Config(stt_device="cuda", stt_device_local="cpu").stt_device_for("api") == "cuda"
    assert Config(stt_device="cpu", stt_device_local="cuda").stt_device_for("api") == "cpu"


def test_stt_model_for_follows_brain_mode():
    # The owner's choice 2026-12-08: the big model on the card in Claude mode, medium on the processor in local mode.
    assert Config(stt_model="large-v3-turbo").stt_model_for("local") == "large-v3-turbo"  # "" = same as stt_model
    cfg = Config(stt_model="large-v3-turbo", stt_model_local="medium.en")
    assert cfg.stt_model_for("local") == "medium.en" and cfg.stt_model_for("api") == "large-v3-turbo"


def test_invalid_stt_model_local_raises():
    with pytest.raises(ValueError, match="stt_model_local"):
        Config(stt_model_local=3)


def test_invalid_stt_device_local_raises():
    with pytest.raises(ValueError):
        Config(stt_device_local="gpu")
    assert Config(stt_device_local="").stt_device_local == ""


# --- the bus trip to a lesson ------------------------------------------------------------------------
def test_bus_settings_default_to_none_at_all():
    cfg = Config()
    assert (cfg.bus_from, cfg.bus_to, cfg.walk_minutes, cfg.arrive_early_minutes) == ("", "", 5, 5)


def test_bus_settings_load_from_toml(tmp_path: Path):
    p = tmp_path / "config.toml"
    p.write_text('bus_from = "Raeplats"\nbus_to = "Tartu Näitused"\nwalk_minutes = 8\narrive_early_minutes = 0\n',
                 encoding="utf-8")
    cfg = load_config(p)
    assert (cfg.bus_from, cfg.bus_to, cfg.walk_minutes, cfg.arrive_early_minutes) == ("Raeplats", "Tartu Näitused", 8, 0)


@pytest.mark.parametrize("name", ["walk_minutes", "arrive_early_minutes"])
@pytest.mark.parametrize("value", [-1, 61, 5.5, "5", True, None])
def test_bus_minutes_must_be_whole_numbers_from_0_to_60(name, value):
    with pytest.raises(ValueError, match="0 to 60"):
        Config(**{name: value})


@pytest.mark.parametrize("value", [0, 60])
def test_bus_minutes_edges_are_allowed(value):
    assert Config(walk_minutes=value, arrive_early_minutes=value).walk_minutes == value


@pytest.mark.parametrize("name", ["bus_from", "bus_to"])
def test_bus_stops_must_be_text(name):
    with pytest.raises(ValueError, match="text"):
        Config(**{name: 5})


def test_llama_mmproj_defaults_to_none_and_loads_from_the_file(tmp_path):
    assert Config().llama_mmproj == ""
    p = tmp_path / "config.toml"
    p.write_text("llama_mmproj = 'C:\\m\\mmproj-BF16.gguf'\n", encoding="utf-8")
    assert load_config(p).llama_mmproj == r"C:\m\mmproj-BF16.gguf"


def test_llama_mmproj_in_args_message_points_to_the_setting():
    with pytest.raises(ValueError, match="llama_mmproj"):
        Config(llama_args="--mmproj p.gguf")


def test_bus_places_default_empty_and_load_from_toml(tmp_path: Path):
    assert Config().bus_places == []
    p = tmp_path / "config.toml"
    p.write_text('bus_places = ["Kampus", "Näitused"]\n', encoding="utf-8")
    assert load_config(p).bus_places == ["Kampus", "Näitused"]


@pytest.mark.parametrize("value", ["Kampus", [1], [""], None])
def test_bus_places_must_be_a_list_of_words(value):
    with pytest.raises(ValueError, match="bus_places"):
        Config(bus_places=value)


def test_cad_print_settings_default_and_reject_negative():
    cfg = Config()
    assert (cfg.cad_print_gap_mm, cfg.cad_gear_backlash_mm, cfg.cad_press_fit_mm, cfg.cad_nozzle_mm,
            cfg.cad_default_module) == (0.3, 0.3, 0.1, 0.4, 1.5)
    with pytest.raises(ValueError, match="cad_print_gap_mm"):
        Config(cad_print_gap_mm=-1)
    with pytest.raises(ValueError, match="cad_nozzle_mm"):
        Config(cad_nozzle_mm=2.0)


def test_phone_access_is_owner_unless_set_to_tailnet(tmp_path):
    assert Config().phone_access == "owner"
    assert Config(phone_access="tailnet").phone_access == "tailnet"
    (tmp_path / "config.toml").write_text('phone_access = "tailnet"\n', encoding="utf-8")
    assert load_config(tmp_path / "config.toml").phone_access == "tailnet"
    for bad in ("everyone", "Owner", "", None, True):
        with pytest.raises(ValueError, match="phone_access"):
            Config(phone_access=bad)


def test_phone_access_is_file_only():
    with pytest.raises(ValueError, match="can't be changed here"):
        validate_settings(Config(), {"phone_access": "tailnet"})


def test_saving_a_setting_with_no_config_toml_creates_the_file(tmp_path: Path):
    # what the page's Save does on a fresh checkout that has no config.toml yet
    p = tmp_path / "config.toml"
    save_settings(p, {"units": "imperial"})
    assert load_config(p).units == "imperial"


def test_auto_memory_setting(tmp_path):
    assert Config().auto_memory is True
    assert validate_settings(Config(), {"auto_memory": False}).auto_memory is False
    for bad in ("no", 0, None):
        with pytest.raises(ValueError, match="Remember things automatically must be on or off"):
            validate_settings(Config(), {"auto_memory": bad})
    p = tmp_path / "config.toml"
    save_settings(p, {"auto_memory": False})
    assert load_config(p).auto_memory is False


def test_cad_python_defaults_to_the_cadquery_venv_and_loads_from_the_file(tmp_path):
    assert Config().cad_python == r"C:\Jarvis-CAD\.venv\Scripts\python.exe"
    p = tmp_path / "config.toml"
    p.write_text("cad_python = 'D:\\cq\\python.exe'\n", encoding="utf-8")
    assert load_config(p).cad_python == r"D:\cq\python.exe"


@pytest.mark.parametrize("value", [5, "", "   "])
def test_cad_python_must_be_a_path(value):
    with pytest.raises(ValueError, match="cad_python"):
        Config(cad_python=value)


def test_simulation_defaults_and_limits(tmp_path):
    c = Config()
    assert (c.freecad_cmd, c.sim_max_minutes, c.sim_run_minutes, c.sim_max_nodes) == ("", 30.0, 15.0, 400_000)
    assert Config(sim_max_nodes=1_000_000).sim_max_nodes == 1_000_000
    for bad in ({"sim_max_minutes": 0}, {"sim_max_minutes": 241}, {"sim_run_minutes": 0},
                {"sim_run_minutes": 121}, {"freecad_cmd": 5}, {"sim_max_nodes": 9_999},
                {"sim_max_nodes": 10_000_001}, {"sim_max_nodes": 400_000.5}, {"sim_max_nodes": True}):
        with pytest.raises(ValueError):
            Config(**bad)


def test_unrestricted_setting(tmp_path):
    assert (Config().unrestricted, Config().llama_lora, Config().llama_lora_scale) == (False, "", 1.1)
    assert validate_settings(Config(), {"unrestricted": True}).unrestricted is True
    with pytest.raises(ValueError):
        validate_settings(Config(), {"unrestricted": "yes"})
    for key in ("llama_lora", "llama_lora_scale"):
        with pytest.raises(ValueError):
            validate_settings(Config(), {key: "x"})  # set in the file only
    p = tmp_path / "config.toml"
    save_settings(p, {"unrestricted": True})
    assert load_config(p).unrestricted is True


@pytest.mark.parametrize("bad", [{"unrestricted": 1}, {"llama_lora": 5}, {"llama_lora_scale": 0},
                                 {"llama_lora_scale": 2.5}, {"llama_lora_scale": True}, {"llama_lora_scale": "1"},
                                 {"llama_args": "-m q.gguf --lora x.gguf", "llama_lora": "y.gguf"}])
def test_bad_unrestricted_values(bad):
    with pytest.raises(ValueError):
        Config(**bad)
