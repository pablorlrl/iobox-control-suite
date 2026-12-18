"""Persistent JSON configuration for IoBox Control Suite."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "theme": "dark",  # "dark", "light", "system"
    "ui_mode": "basic",  # "basic" or "advanced"
    "serial": {
        "baudrate": 19200,
        "timeout": 1.0,
        "refresh_interval_ms": 3000,
    },
    "scheduler": {
        "sync_on_startup": True,
    },
    "board_profiles": {},  # e.g. {"COM3": {"alias": "Pump Rack", "channels": 8, "device_id": ""}}
    "schedules": [],
    "sequences": {},
}


def get_app_base_dir() -> Path:
    """Return directory alongside the executable (frozen) or script (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled asset path for both source runs and PyInstaller builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / relative_path
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent.parent / relative_path


class ConfigManager:
    """Loads and saves application settings, board profiles, and schedules."""

    def __init__(self, path: Path | None = None):
        self.path = path if path is not None else get_app_base_dir() / "iobox_config.json"
        self.data: dict[str, Any] = self._deep_copy_defaults()
        self.load()

    @staticmethod
    def _deep_copy_defaults() -> dict[str, Any]:
        return json.loads(json.dumps(DEFAULT_CONFIG))

    def load(self) -> dict[str, Any]:
        self.data = self._deep_copy_defaults()
        if not self.path.exists():
            return self.data
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._merge(self.data, loaded)
        except Exception:
            # Keep defaults if config file is corrupted
            pass
        return self.data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    @classmethod
    def _merge(cls, target: dict[str, Any], source: dict[str, Any]) -> None:
        for key, value in source.items():
            if isinstance(value, dict) and isinstance(target.get(key), dict):
                cls._merge(target[key], value)
            else:
                target[key] = value

    # Convenience accessors
    @property
    def theme(self) -> str:
        return str(self.data.get("theme", "dark"))

    @theme.setter
    def theme(self, value: str) -> None:
        self.data["theme"] = value

    @property
    def ui_mode(self) -> str:
        mode = str(self.data.get("ui_mode", "basic")).lower()
        return mode if mode in ("basic", "advanced") else "basic"

    @ui_mode.setter
    def ui_mode(self, value: str) -> None:
        self.data["ui_mode"] = "advanced" if str(value).lower() == "advanced" else "basic"

    @property
    def baudrate(self) -> int:
        return int(self.data["serial"].get("baudrate", 19200))

    @baudrate.setter
    def baudrate(self, value: int) -> None:
        self.data["serial"]["baudrate"] = int(value)

    @property
    def timeout(self) -> float:
        return float(self.data["serial"].get("timeout", 1.0))

    @timeout.setter
    def timeout(self, value: float) -> None:
        self.data["serial"]["timeout"] = float(value)

    @property
    def refresh_interval_ms(self) -> int:
        return int(self.data["serial"].get("refresh_interval_ms", 3000))

    @refresh_interval_ms.setter
    def refresh_interval_ms(self, value: int) -> None:
        self.data["serial"]["refresh_interval_ms"] = int(value)

    @property
    def sync_on_startup(self) -> bool:
        return bool(self.data["scheduler"].get("sync_on_startup", True))

    @sync_on_startup.setter
    def sync_on_startup(self, value: bool) -> None:
        self.data["scheduler"]["sync_on_startup"] = bool(value)

    def get_board_profile(self, port: str) -> dict[str, Any]:
        return dict(self.data.get("board_profiles", {}).get(port, {}))

    def get_channel_count(self, port: str) -> int:
        profile = self.data.get("board_profiles", {}).get(port, {})
        return int(profile.get("channels", 0))

    def get_port_alias(self, port: str) -> str:
        profile = self.data.get("board_profiles", {}).get(port, {})
        return str(profile.get("alias", "")).strip()

    def set_board_profile(self, port: str, alias: str, channels: int, device_id: str = "") -> None:
        self.data.setdefault("board_profiles", {})[port] = {
            "alias": alias.strip(),
            "channels": int(channels),
            "device_id": device_id.strip(),
        }

    def remove_board_profile(self, port: str) -> None:
        self.data.get("board_profiles", {}).pop(port, None)
