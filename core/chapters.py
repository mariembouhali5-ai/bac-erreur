"""Chapter configs (allowed tools, forbidden shortcuts, common mistakes)."""
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "chapter_config.json"


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def list_chapters() -> list[str]:
    return list(load_config()["chapters"])


def get_chapter(name: str | None = None) -> dict:
    """Return the config for a chapter (case-insensitive). None -> default chapter."""
    cfg = load_config()
    name = name or cfg["default_chapter"]
    for key, chapter in cfg["chapters"].items():
        if key.lower() == name.strip().lower():
            return {"name": key, "verified": cfg.get("VERIFIED", False), **chapter}
    raise KeyError(f"Unknown chapter {name!r}. Available: {list(cfg['chapters'])}")
