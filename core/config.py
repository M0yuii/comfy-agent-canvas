"""Configuration management for comfy-agent-canvas (zero third-party dependencies)."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = REPO_ROOT / "workflows"


def get_data_dir() -> Path:
    env_dir = os.environ.get("COMFY_CANVAS_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (REPO_ROOT / "data").resolve()


def get_config_path() -> Path:
    env_cfg = os.environ.get("COMFY_CANVAS_CONFIG", "").strip()
    if env_cfg:
        return Path(env_cfg).expanduser().resolve()
    return get_data_dir() / "config.json"


DEFAULT_CONFIG: dict[str, Any] = {
    "app_title": "Comfy Agent Canvas",
    "comfy_url": "http://127.0.0.1:8188",
    "comfy_auto_start": False,
    "comfy_root": "",
    "comfy_start_args": "--windows-standalone-build",
    "webui_host": "127.0.0.1",
    "webui_port": 7865,
    "gallery_dir": "",
    "extra_galleries": [],
    "default_workflow": "sdxl_standard",
    "default_checkpoint": "",
    "default_unet": "",
    "default_clip": "",
    "default_clip_type": "lumina2",
    "default_vae": "",
    "default_sampler": "euler",
    "default_scheduler": "simple",
    "default_steps": 20,
    "default_cfg": 5.5,
    "default_width": 1024,
    "default_height": 1024,
    "default_negative_prompt": (
        "low quality, worst quality, bad anatomy, extra digits, missing digits, "
        "extra limbs, blurry, watermark, signature"
    ),
    "character_presets": [
        {
            "id": "starlight_catgirl",
            "label": "星空猫娘示例",
            "prompt": (
                "cute purple-haired anime catgirl with fluffy long wavy hair, "
                "cat ears, glowing star hairpin, starry navy dress, warm smile, masterpiece"
            ),
        },
        {
            "id": "cozy_study",
            "label": "治愈系窗边",
            "prompt": (
                "cozy sunlit room by a large window, warm afternoon sunlight, "
                "floating dust motes, detailed anime background, peaceful atmosphere"
            ),
        },
    ],
    "style_presets": [
        {
            "id": "default",
            "label": "默认直出",
            "description": "使用当前选择的模型与单张 LoRA 直接出图",
            "workflow": "",
            "steps": None,
            "cfg": None,
            "upscale": 1.0,
            "loras": [],
        },
        {
            "id": "hd_2k",
            "label": "2K 高清精修",
            "description": "出图后自动 1.5x Lanczos 放大并低重绘精修（长边上限 2048 保护显存）",
            "workflow": "",
            "steps": None,
            "cfg": None,
            "upscale": 1.5,
            "upscale_denoise": 0.35,
            "loras": [],
        },
    ],
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


def load_config() -> dict[str, Any]:
    cfg_path = get_config_path()
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if cfg_path.is_file():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg = _deep_merge(cfg, raw)
        except Exception:
            pass
    else:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    # Environment variable overrides
    if os.environ.get("COMFY_URL", "").strip():
        cfg["comfy_url"] = os.environ["COMFY_URL"].strip().rstrip("/")
    else:
        cfg["comfy_url"] = str(cfg.get("comfy_url", "http://127.0.0.1:8188")).strip().rstrip("/")

    if os.environ.get("COMFY_ROOT", "").strip():
        cfg["comfy_root"] = os.environ["COMFY_ROOT"].strip()
    if os.environ.get("COMFY_GALLERY_DIR", "").strip():
        cfg["gallery_dir"] = os.environ["COMFY_GALLERY_DIR"].strip()
    if os.environ.get("COMFY_WEBUI_PORT", "").strip():
        try:
            cfg["webui_port"] = int(os.environ["COMFY_WEBUI_PORT"].strip())
        except ValueError:
            pass
    if os.environ.get("COMFY_WEBUI_HOST", "").strip():
        cfg["webui_host"] = os.environ["COMFY_WEBUI_HOST"].strip()

    return cfg


def save_config(new_cfg: dict[str, Any]) -> dict[str, Any]:
    current = load_config()
    merged = _deep_merge(current, new_cfg)
    merged["comfy_url"] = str(merged.get("comfy_url", "http://127.0.0.1:8188")).strip().rstrip("/")
    cfg_path = get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def get_gallery_dir(cfg: dict[str, Any] | None = None) -> Path:
    c = cfg or load_config()
    raw = str(c.get("gallery_dir", "") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (REPO_ROOT / p).resolve()
        return p
    return (get_data_dir() / "gallery").resolve()


def get_extra_galleries(cfg: dict[str, Any] | None = None) -> list[dict[str, str]]:
    c = cfg or load_config()
    items = c.get("extra_galleries", [])
    result: list[dict[str, str]] = []
    if not isinstance(items, list):
        return result
    for item in items:
        if not isinstance(item, dict):
            continue
        gid = str(item.get("id", "")).strip()
        label = str(item.get("label", gid)).strip() or gid
        path_str = str(item.get("path", "")).strip()
        if gid and path_str:
            result.append({"id": gid, "label": label, "path": path_str})
    return result
