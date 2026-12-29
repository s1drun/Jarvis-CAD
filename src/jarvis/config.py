"""Configuration: config.toml for settings, .env for secrets."""

from __future__ import annotations

import dataclasses
import json
import os
import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

AUDIO_MODES = ("headset", "speakers")
STT_DEVICES = ("cuda", "cpu")
BRAIN_MODES = ("api", "local")  # Claude, or a model running on this PC
PHONE_REMINDERS = ("away", "always", "off")
PHONE_ACCESS = ("owner", "tailnet")  # who gets in through `tailscale serve`: the PC owner's login only, or anyone
LOCAL_ENGINES = ("ollama", "llama")  # what runs the local model: Ollama, or llama.cpp's llama-server
_LOCAL_HOSTS = ("127.0.0.1", "localhost")
_HOST_OR_PORT = re.compile(r"(?:^|\s)--(?:host|port)(?:\s|=|$)")
_MMPROJ = re.compile(r"(?:^|\s)(?:--mmproj|-mm)(?:\s|=|$)")
_MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/-]+$")


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Jarvis"


@dataclass(frozen=True)
class Config:
    home_city: str | None = None
    units: str = "metric"
    wake_threshold: float = 0.5
    mic_gain: float = 1.0  # software boost for a quiet microphone (1 = none)
    audio_mode: str = "headset"
    stt_device: str = "cuda"
    tts_device: str = "cpu"  # Kokoro, the voice: "cuda" needs a CUDA build of PyTorch (config.toml only)
    stt_device_local: str = ""  # the speech model's device while the local model runs ("" = same as stt_device)
    stt_model: str = "small.en"
    stt_model_local: str = ""  # the speech model while the local model runs ("" = same as stt_model)
    tts_voice: str = "bm_daniel"
    model_default: str = "claude-haiku-5-5"
    model_smart: str = "claude-sonnet-5-5"
    duck_ratio: float = 0.3
    web_port: int = 8765
    open_window: bool = True
    brain_mode: str = "api"
    local_model: str = "qwen3:14b"
    local_vision_model: str = "qwen2.5vl:7b"  # for screen vision in local mode
    game_mode: bool = True  # a game starts: Jarvis moves to Claude and frees the graphics card; back when it closes
    game_processes: list[str] = field(default_factory=list)  # exe names that count as games, e.g. ["Cyberpunk2077.exe"]
    phone_reminders: str = "away"  # timers/reminders also pushed to the phone: "away" (PC idle 5 min, paused or muted), "always", "off"
    phone_access: str = "owner"  # "owner": only the PC owner's Tailscale login gets in from other devices; "tailnet": any (config.toml only)
    auto_memory: bool = True  # Jarvis saves lasting facts from a chat by himself (shown with Undo in the chat)
    morning_briefing: bool = True  # said by itself the first time the user is at the PC in the morning
    ollama_url: str = "http://127.0.0.1:11434"
    local_engine: str = "ollama"  # "llama": Jarvis starts and stops llama-server (these four are set in config.toml)
    llama_server: str = ""  # path to llama-server.exe
    llama_args: str = ""  # its model and options, as in the .bat file, without --host and --port
    llama_url: str = "http://127.0.0.1:8081"
    bus_from: str = ""  # the bus stop you walk to ("Your stop"); with bus_to empty: no bus advice at all
    bus_to: str = ""  # the stop you get off at ("Tartu Naitused"), by the stop's name in Tartu's timetable
    bus_places: list[str] = field(default_factory=list)  # words in a location where the bus goes (["Kampus"]); empty: advice for every event
    walk_minutes: int = 5  # from home to bus_from
    arrive_early_minutes: int = 5  # how long before a lesson starts you want to be there
    cad_print_gap_mm: float = 0.3  # 3D printing: added to a moving fit's hole radius
    cad_gear_backlash_mm: float = 0.3  # total gear backlash along the pitch circle
    cad_press_fit_mm: float = 0.1  # added to a press-fit hole's diameter
    cad_nozzle_mm: float = 0.4  # sets the smallest gear module (2.5 x nozzle) and the thinnest wall
    cad_default_module: float = 1.5  # gear module (tooth size) unless the user says another
    llama_mmproj: str = ""  # Qwen4's vision projector (mmproj .gguf): llama-server then answers screen questions itself
    cad_python: str = r"C:\Jarvis-CAD\.venv\Scripts\python.exe"  # a venv with CadQuery: runs cad_script
    freecad_cmd: str = ""  # FreeCAD's freecadcmd.exe: runs the simulations; empty = not set up
    sim_max_minutes: float = 30.0  # one whole simulation study
    sim_run_minutes: float = 15.0  # one solver run inside a study
    sim_max_nodes: int = 400_000  # a study never starts a finer run whose mesh would pass this many nodes (the upper
    # bound: the memory free when a study starts may lower it, see jarvis.sim.memory)
    llama_lora: str = ""  # an add-on (LoRA .gguf) that makes the local model unrestricted; empty = not set up
    llama_lora_scale: float = 1.1  # how strongly it is applied while `unrestricted` is on
    unrestricted: bool = False  # the local model answers with the add-on applied
    data_dir: Path = field(default_factory=_default_data_dir)

    def __post_init__(self) -> None:
        if self.brain_mode not in BRAIN_MODES:
            raise ValueError("Brain must be 'api' or 'local'")
        if not isinstance(self.local_model, str) or not _MODEL_NAME.match(self.local_model):
            raise ValueError("Local model must be an Ollama model name like qwen3:14b")
        if not isinstance(self.local_vision_model, str) or not _MODEL_NAME.match(self.local_vision_model):
            raise ValueError("Local vision model must be an Ollama model name like qwen2.5vl:7b")
        self._check_llama()
        if not isinstance(self.unrestricted, bool):
            raise ValueError("Unrestricted must be on or off")
        if not isinstance(self.cad_python, str) or not self.cad_python.strip():
            raise ValueError("cad_python must be the path to the python.exe of a venv with CadQuery")
        if not isinstance(self.freecad_cmd, str):
            raise ValueError("freecad_cmd must be the path to FreeCAD's freecadcmd.exe")
        for name, high in ("sim_max_minutes", 240), ("sim_run_minutes", 120):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= high:
                raise ValueError(f"{name} must be between 1 and {high} minutes")
        v = self.sim_max_nodes
        if isinstance(v, bool) or not isinstance(v, int) or not 10_000 <= v <= 10_000_000:
            raise ValueError("sim_max_nodes must be a whole number between 10000 and 10000000")
        if not isinstance(self.game_mode, bool):
            raise ValueError("game_mode must be true or false")
        procs = self.game_processes
        if not isinstance(procs, list) or not all(isinstance(p, str) and p.strip() and "\\" not in p and "/" not in p
                                                  for p in procs):
            raise ValueError("game_processes must be a list of program names like [\"Cyberpunk2077.exe\"]")
        if not isinstance(self.morning_briefing, bool):
            raise ValueError("Morning briefing must be on or off")
        if not isinstance(self.auto_memory, bool):
            raise ValueError("Remember things automatically must be on or off")
        if self.phone_reminders not in PHONE_REMINDERS:
            raise ValueError("Phone reminders must be 'away', 'always' or 'off'")
        if self.phone_access not in PHONE_ACCESS:
            raise ValueError(f"phone_access must be one of {PHONE_ACCESS}, got {self.phone_access!r}")
        if self.audio_mode not in AUDIO_MODES:
            raise ValueError(f"audio_mode must be one of {AUDIO_MODES}, got {self.audio_mode!r}")
        if self.stt_device not in STT_DEVICES:
            raise ValueError(f"stt_device must be one of {STT_DEVICES}, got {self.stt_device!r}")
        if self.tts_device not in STT_DEVICES:
            raise ValueError(f"tts_device must be one of {STT_DEVICES}, got {self.tts_device!r}")
        if self.stt_device_local not in ("", *STT_DEVICES):
            raise ValueError(f"stt_device_local must be \"\" or one of {STT_DEVICES}, got {self.stt_device_local!r}")
        if not isinstance(self.stt_model_local, str):
            raise ValueError("stt_model_local must be text, a Whisper model name like \"medium.en\"")
        gain = self.mic_gain
        if isinstance(gain, bool) or not isinstance(gain, (int, float)) or not 1 <= gain <= 20:
            raise ValueError("Mic gain must be a number from 1 to 20")
        if self.units not in ("metric", "imperial"):
            raise ValueError(f"units must be 'metric' or 'imperial', got {self.units!r}")
        for name in ("bus_from", "bus_to"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"{name} must be text, a bus stop's name")
        places = self.bus_places
        if not isinstance(places, list) or not all(isinstance(p, str) and p.strip() for p in places):
            raise ValueError("bus_places must be a list of words like [\"Kampus\"]")
        for name, top in (("cad_print_gap_mm", 2.0), ("cad_gear_backlash_mm", 2.0), ("cad_press_fit_mm", 1.0)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= top:
                raise ValueError(f"{name} must be a number of millimetres from 0 to {top:g}")
        nozzle = self.cad_nozzle_mm
        if isinstance(nozzle, bool) or not isinstance(nozzle, (int, float)) or not 0.1 <= nozzle <= 1.2:
            raise ValueError("cad_nozzle_mm must be the printer's nozzle size in millimetres, 0.1 to 1.2")
        module = self.cad_default_module
        if isinstance(module, bool) or not isinstance(module, (int, float)) or not 0.3 <= module <= 10:
            raise ValueError("cad_default_module must be a gear module in millimetres, 0.3 to 10")
        for name in ("walk_minutes", "arrive_early_minutes"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 60:
                raise ValueError(f"{name} must be a whole number of minutes from 0 to 60")

    def stt_device_for(self, mode: str) -> str:
        """Where the speech model runs in this brain mode: the local model fills the graphics card, so it may differ."""
        return (self.stt_device_local or self.stt_device) if mode == "local" else self.stt_device

    def stt_model_for(self, mode: str) -> str:
        """Which speech model runs in this brain mode: on the processor (local mode) a smaller one is quicker."""
        return (self.stt_model_local or self.stt_model) if mode == "local" else self.stt_model

    def _check_llama(self) -> None:
        if self.local_engine not in LOCAL_ENGINES:
            raise ValueError(f"local_engine must be one of {LOCAL_ENGINES}, got {self.local_engine!r}")
        for name in ("llama_server", "llama_args", "llama_url", "llama_mmproj", "llama_lora"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"{name} must be text")
        scale = self.llama_lora_scale
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not 0 < scale <= 2:
            raise ValueError("llama_lora_scale must be a number above 0, up to 2")
        if self.llama_lora.strip() and re.search(r"(?:^|\s)--lora", self.llama_args):
            raise ValueError("llama_args can't have --lora when llama_lora is set: Jarvis adds it")
        try:
            url = urlsplit(self.llama_url)
            port = url.port
        except ValueError:
            raise ValueError("llama_url must look like http://127.0.0.1:8081") from None
        if url.scheme != "http" or url.hostname not in _LOCAL_HOSTS or port is None:
            raise ValueError("llama_url must be http on this PC with a port, like http://127.0.0.1:8081")
        if _HOST_OR_PORT.search(self.llama_args):
            raise ValueError("llama_args must not contain --host or --port: Jarvis adds them (the port comes from "
                             "llama_url)")
        if _MMPROJ.search(self.llama_args):
            raise ValueError("llama_args must not contain --mmproj or -mm: put the projector in llama_mmproj")
        if self.local_engine == "llama" and not self.llama_server.strip():
            raise ValueError("local_engine = \"llama\" needs llama_server, the path to llama-server.exe")


def load_config(path: Path) -> Config:
    """Load config.toml (missing file -> defaults) and .env secrets into the environment.

    ValueError naming the file if it is not UTF-8 text or not TOML."""
    load_dotenv(Path(path).parent / ".env")
    data: dict = {}
    if Path(path).exists():
        try:
            # utf-8-sig: Notepad and PowerShell 5.1 put a byte order mark first, which tomllib won't take
            data = tomllib.loads(Path(path).read_bytes().decode("utf-8-sig"))
        except UnicodeDecodeError:
            raise ValueError(f"{path} is not UTF-8 text: save it again as UTF-8") from None
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"{path} has a mistake in it: {e}") from None
    return _config_from(data)


def _config_from(data: dict) -> Config:
    known = {f.name for f in fields(Config)}
    kwargs = {k: v for k, v in data.items() if k in known}
    if "data_dir" in kwargs:
        kwargs["data_dir"] = Path(kwargs["data_dir"])
    return Config(**kwargs)


# Settings the interface may change. Voices: British Kokoro voices only (the pipeline speaks British English).
EDITABLE = ("tts_voice", "wake_threshold", "home_city", "units", "audio_mode", "brain_mode", "local_model",
            "unrestricted", "morning_briefing", "phone_reminders", "auto_memory")
_VOICE = re.compile(r"^b[fm]_[a-z]+$")


def validate_settings(config: Config, changes: dict) -> Config:
    """A copy of `config` with `changes` applied. ValueError (readable) on anything not allowed."""
    clean: dict = {}
    for key, value in changes.items():
        if key not in EDITABLE:
            raise ValueError(f"{key} can't be changed here")
        if key == "tts_voice":
            if not isinstance(value, str) or not _VOICE.match(value):
                raise ValueError(f"Unknown voice {value!r}")
        elif key == "wake_threshold":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.1 <= value <= 0.95:
                raise ValueError("Wake sensitivity must be between 0.1 and 0.95")
            value = float(value)
        elif key == "home_city":
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Home city can't be empty")
            value = value.strip()
        elif key == "morning_briefing":
            if not isinstance(value, bool):
                raise ValueError("Morning briefing must be on or off")
        elif key == "auto_memory":
            if not isinstance(value, bool):
                raise ValueError("Remember things automatically must be on or off")
        elif key == "local_model" and isinstance(value, str):
            value = value.strip()  # the rest is checked by Config itself
        clean[key] = value
    try:
        return dataclasses.replace(config, **clean)
    except (TypeError, ValueError) as e:
        raise ValueError(str(e)) from None


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")  # TOML wants DEL escaped as well


def save_settings(path: Path, changes: dict) -> None:
    """Set keys in config.toml, keeping every other line (and comment) as it is.

    Never leaves the file empty or unloadable: the new text is checked first (ValueError, and nothing is written,
    if it would not load), written to a temporary file beside it, flushed to the disk and then swapped in."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    for key, value in changes.items():
        line = f"{key} = {_toml_value(value)}"
        for i, existing in enumerate(lines):
            if not existing.lstrip().startswith("#") and existing.split("=", 1)[0].strip() == key:
                lines[i] = line
                break
        else:
            lines.insert(0, line)
    text = "\n".join(lines) + "\n"
    try:
        raw = text.encode("utf-8")  # half an emoji (a lone surrogate) can't be written
        _config_from(tomllib.loads(text))
    except (TypeError, ValueError) as e:
        raise ValueError(f"That can't be saved: {path.name} would no longer load ({e})") from None
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def save_home_city(path: Path, city: str) -> None:
    """Set home_city in config.toml, keeping every other line as it is."""
    save_settings(path, {"home_city": city})
