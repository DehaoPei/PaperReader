#!/usr/bin/env python3

import copy
import json
import os
import sys
from functools import lru_cache
from pathlib import Path


def get_temp_dir() -> Path:
    """Get platform-appropriate temp directory for daily papers data.

    On Windows: ~/tmp/ (e.g., C:/Users/username/tmp/)
    On Linux/Mac: /tmp/
    """
    if sys.platform == 'win32':
        # Windows: use user's home directory under ~/tmp
        tmp_dir = Path.home() / 'tmp'
    else:
        # Linux/Mac: use /tmp
        tmp_dir = Path('/tmp')

    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


DEFAULT_CONFIG = {
    "paths": {
        "obsidian_vault": "~/ObsidianVault",
        "paper_notes_folder": "论文笔记",
        "daily_papers_folder": "DailyPapers",
        "concepts_folder": "_概念",
        "zotero_db": "~/Zotero/zotero.sqlite",
        "zotero_storage": "~/Zotero/storage",
    },
    "daily_papers": {
        "keywords": [
            "world model",
            "diffusion model",
            "embodied ai",
            "3d gaussian splatting",
            "4d gaussian splatting",
            "sim-to-real",
            "sim2real",
            "robot simulation",
        ],
        "negative_keywords": [
            "medical imaging",
            "weather forecast",
            "climate",
            "pet restoration",
            "mri",
            "ct scan",
            "pathology",
            "diagnosis",
            "protein",
            "drug discovery",
            "molecular",
            "audio generation",
            "music generation",
            "speech synthesis",
            "text-to-speech",
            "speech recognition",
            "voice cloning",
            "coding agent",
            "code agent",
            "code generation",
            "software engineering agent",
            "gui agent",
            "computer use",
            "web agent",
            "browser agent",
            "document parsing",
            "document understanding",
            "ocr",
            "rag framework",
            "retrieval augmented",
            "retrieval-augmented",
            "llm memory",
            "long-term memory for llm",
            "text-to-sql",
            "code repair",
            "code review",
            "trading",
            "financial",
        ],
        "domain_boost_keywords": [
            "robot",
            "manipulation",
            "grasping",
            "locomotion",
            "navigation",
            "planning",
            "reinforcement learning",
            "policy learning",
            "visuomotor",
            "action prediction",
        ],
        "arxiv_categories": ["cs.RO", "cs.CV", "cs.AI", "cs.LG"],
        "min_score": 2,
        "top_n": 30,
    },
    "automation": {
        "auto_refresh_indexes": True,
        "git_commit": False,
        "git_push": False,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


@lru_cache(maxsize=1)
def load_user_config() -> dict:
    config = copy.deepcopy(DEFAULT_CONFIG)
    config_dir = Path(__file__).resolve().parent

    for filename in ("user-config.json", "user-config.local.json"):
        config_path = config_dir / filename
        if not config_path.exists():
            continue
        with config_path.open("r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            _deep_merge(config, loaded)

    return config


def _expand(path_value: str) -> Path:
    return Path(path_value).expanduser()


def _zotero_data_dir_from_prefs() -> Path | None:
    profiles_dir = Path.home() / "Library/Application Support/Zotero/Profiles"
    marker = 'user_pref("extensions.zotero.dataDir", "'
    for candidate in profiles_dir.glob("*/prefs.js"):
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            if marker not in line:
                continue
            start = line.find(marker) + len(marker)
            end = line.find('");', start)
            if end == -1:
                continue
            value = line[start:end]
            if value:
                return Path(value).expanduser()
    return None


def _first_existing_path(candidates: list[Path]) -> Path:
    seen: set[Path] = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        if path.exists():
            return path
    return candidates[0]


def paths_config() -> dict:
    return load_user_config()["paths"]


def daily_papers_config() -> dict:
    return load_user_config()["daily_papers"]


def automation_config() -> dict:
    config = load_user_config()["automation"]
    if config.get("git_push") and not config.get("git_commit"):
        config = copy.deepcopy(config)
        config["git_push"] = False
    return config


def obsidian_vault_path() -> Path:
    return _expand(paths_config()["obsidian_vault"])


def paper_notes_dir() -> Path:
    return obsidian_vault_path() / paths_config()["paper_notes_folder"]


def daily_papers_dir() -> Path:
    return obsidian_vault_path() / paths_config()["daily_papers_folder"]


def concepts_dir() -> Path:
    return paper_notes_dir() / paths_config()["concepts_folder"]


def zotero_db_path() -> Path:
    configured = _expand(paths_config()["zotero_db"])
    prefs_dir = _zotero_data_dir_from_prefs()
    return _first_existing_path(
        [
            configured,
            prefs_dir / "zotero.sqlite" if prefs_dir else configured,
            Path.home() / "Documents/MacDocuments/Zotero/zotero.sqlite",
            Path.home() / "Zotero/zotero.sqlite",
        ]
    )


def zotero_storage_dir() -> Path:
    configured = _expand(paths_config()["zotero_storage"])
    prefs_dir = _zotero_data_dir_from_prefs()
    return _first_existing_path(
        [
            configured,
            prefs_dir / "storage" if prefs_dir else configured,
            Path.home() / "Documents/MacDocuments/Zotero/storage",
            Path.home() / "Zotero/storage",
        ]
    )


def auto_refresh_indexes_enabled() -> bool:
    return bool(automation_config()["auto_refresh_indexes"])


def git_commit_enabled() -> bool:
    return bool(automation_config()["git_commit"])


def git_push_enabled() -> bool:
    return bool(automation_config()["git_push"])


# ── Temp directory for intermediate data (Windows/Linux compatible) ──────────

def temp_dir() -> Path:
    """Get platform-appropriate temp directory.

    Windows: ~/tmp/
    Linux/Mac: /tmp/
    """
    return get_temp_dir()


def temp_file_path(filename: str) -> Path:
    """Get full path for a temp file.

    Usage:
        top30_path = temp_file_path('daily_papers_top30.json')
        enriched_path = temp_file_path('daily_papers_enriched.json')
    """
    return temp_dir() / filename
