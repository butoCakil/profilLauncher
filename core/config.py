import json
from pathlib import Path

from .paths import data_dir

CONFIG_PATH = data_dir() / "profiles.json"

DEFAULT_CONFIG = {"profiles": []}


def load_config(path: Path = CONFIG_PATH) -> dict:
    if not path.exists():
        save_config(DEFAULT_CONFIG, path)
        return dict(DEFAULT_CONFIG)
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg: dict, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    tmp.replace(path)   # atomic, biar config tidak korup kalau mati listrik


def get_profile(cfg: dict, name: str) -> dict | None:
    for p in cfg.get("profiles", []):
        if p.get("name", "").lower() == name.lower():
            return p
    return None