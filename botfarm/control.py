"""Bot aus dem Dashboard starten, beenden und einstellen.

Jede Betriebsart hat ihren eigenen Ordner, damit sich Spielgeld und echtes Geld nie vermischen.
Der Bot laeuft als eigener Prozess weiter, auch wenn der Browser geschlossen wird. Ob er laeuft,
erkennt das Dashboard daran, dass er seinen Stand regelmaessig speichert.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(ROOT, "botfarm_settings.json")
MODES = {
    "spielgeld": {"label": "Spielgeld", "dir": "botfarm_state_demo", "command": "paper"},
    "probelauf": {"label": "Probelauf (Bitget, ohne Orders)", "dir": "botfarm_state", "command": "live"},
    "echtgeld": {"label": "Echtgeld (Bitget)", "dir": "botfarm_state", "command": "live"},
}
KEYS = ("BOTFARM_API_KEY", "BOTFARM_API_SECRET", "BOTFARM_API_PASSPHRASE")
DEFAULTS = {
    "capital": 100.0,
    "symbols": ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT", "DOGE/USDT"],
    "timeframe": "15m",
    "start_bots": 3,
    "max_leverage": 3,
    "short": True,
    "news": True,
}
ALIVE_SECONDS = 90  # so lange darf der letzte gespeicherte Stand alt sein, damit der Bot als laufend gilt


def state_dir(mode: str) -> str:
    return os.path.join(ROOT, MODES[mode]["dir"])


def load_settings() -> dict:
    try:
        with open(SETTINGS_FILE) as fh:
            return {**DEFAULTS, **json.load(fh)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(settings: dict) -> None:
    with open(SETTINGS_FILE, "w") as fh:
        json.dump({k: settings[k] for k in DEFAULTS}, fh, indent=1)


def keys_present() -> bool:
    return all(os.environ.get(k) for k in KEYS)


def store_keys(values: dict) -> None:
    """Schluessel fuer diese Sitzung setzen und unter Windows dauerhaft im Benutzerkonto speichern."""
    for name, value in values.items():
        if value:
            os.environ[name] = value
            if os.name == "nt":
                subprocess.run(["setx", name, value], capture_output=True, check=False)


def last_beat(mode: str) -> float | None:
    path = os.path.join(state_dir(mode), "state.json")
    return os.path.getmtime(path) if os.path.exists(path) else None


def running_mode() -> str | None:
    """Welche Betriebsart gerade laeuft (oder None)."""
    for mode in ("spielgeld", "probelauf"):  # probelauf und echtgeld teilen sich den Ordner
        beat = last_beat(mode)
        if beat and time.time() - beat < ALIVE_SECONDS and not _flag(mode, "QUIT"):
            if mode == "probelauf":
                return "echtgeld" if _real_orders() else "probelauf"
            return mode
    starting = _read(os.path.join(ROOT, "botfarm_runner.json"))
    if starting and time.time() - starting.get("started", 0) < 240:
        return starting["mode"]  # gerade gestartet, sucht noch Strategien
    return None


def _real_orders() -> bool:
    live = _read(os.path.join(state_dir("probelauf"), "live.json"))
    return bool(live and live.get("real_orders"))


def _flag(mode: str, name: str) -> bool:
    return os.path.exists(os.path.join(state_dir(mode), name))


def _read(path: str) -> dict | None:
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def command(mode: str, settings: dict) -> list[str]:
    args = [sys.executable, "-m", "botfarm", MODES[mode]["command"], "--exchange", "bitget",
            "--symbols", ",".join(settings["symbols"]), "--timeframe", settings["timeframe"],
            "--capital", str(settings["capital"]), "--start-bots", str(settings["start_bots"])]
    if mode == "spielgeld":
        args += ["--max-leverage", str(settings["max_leverage"])] + (["--short"] if settings["short"] else [])
    else:
        args += ["--uta"] + (["--real-orders"] if mode == "echtgeld" else [])
    if not settings["news"]:
        args.append("--no-news")
    return args


def start(mode: str, settings: dict) -> None:
    """Bot im Hintergrund starten. Ausgaben landen in bot.log im Ordner der Betriebsart."""
    folder = state_dir(mode)
    os.makedirs(folder, exist_ok=True)
    for name in ("QUIT", "STOP"):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            os.remove(path)
    env = {**os.environ, "BOTFARM_STATE_DIR": folder, "PYTHONUNBUFFERED": "1"}
    log = open(os.path.join(folder, "bot.log"), "a", encoding="utf-8")
    log.write(f"\n===== {time.strftime('%d.%m.%Y %H:%M:%S')} gestartet: {MODES[mode]['label']} =====\n")
    log.flush()
    flags = 0
    if os.name == "nt":  # ohne eigenes Fenster und unabhaengig vom Dashboard
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(command(mode, settings), cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                     stdin=subprocess.DEVNULL, creationflags=flags, start_new_session=os.name != "nt")
    with open(os.path.join(ROOT, "botfarm_runner.json"), "w") as fh:
        json.dump({"mode": mode, "started": time.time()}, fh)


def stop(mode: str) -> None:
    """Bot beenden. Positionen bleiben, wie sie sind (bei Echtgeld: auch auf der Boerse)."""
    _touch(mode, "QUIT")
    _forget_runner()


def emergency(mode: str) -> None:
    """Not-Aus: alles verkaufen, danach handelt der Bot nicht mehr."""
    _touch(mode, "STOP")


def reset(mode: str) -> str | None:
    """Stand dieser Betriebsart zur Seite legen (nichts wird geloescht). Nur wenn der Bot nicht laeuft."""
    folder = state_dir(mode)
    if not os.path.exists(folder):
        return None
    archive = f"{folder}_alt_{time.strftime('%Y%m%d_%H%M%S')}"
    os.replace(folder, archive)
    return archive


def log_tail(mode: str, lines: int = 40) -> str:
    path = os.path.join(state_dir(mode), "bot.log")
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        return "".join(fh.readlines()[-lines:])


def _touch(mode: str, name: str) -> None:
    folder = state_dir(mode)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, name), "w").close()


def _forget_runner() -> None:
    path = os.path.join(ROOT, "botfarm_runner.json")
    if os.path.exists(path):
        os.remove(path)
