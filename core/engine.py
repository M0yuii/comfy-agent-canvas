"""Core ComfyUI bridge, asset discovery, gallery manager, and client config generator."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import shlex
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .config import (
    REPO_ROOT,
    get_data_dir,
    get_extra_galleries,
    get_gallery_dir,
    load_config,
)
from .workflows import (
    build_custom_workflow,
    build_flux_unet_workflow,
    build_sdxl_workflow,
    list_workflows,
)

# Always bypass system HTTP proxy for local ComfyUI calls
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_ASSET_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv"}
MEDIA_EXTS = IMG_EXTS | VIDEO_EXTS
MEDIA_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
}


def is_video_ext(ext: str) -> bool:
    return ext.lower() in VIDEO_EXTS


def _pick_best_output(outputs: dict[str, Any]) -> dict[str, Any] | None:
    """Select the primary generated file from ComfyUI history outputs.

    Handles SaveImage, PreviewImage, VHS_VideoCombine (puts mp4/webm under 'gifs'),
    and native ComfyUI SaveVideo (puts mp4 under 'images' with animated=[true] or under 'videos').
    """
    candidates: list[tuple[int, dict[str, Any]]] = []
    for node_out in outputs.values():
        if not isinstance(node_out, dict):
            continue
        for key in ("videos", "gifs", "images"):
            items = node_out.get(key)
            if not items or not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict) or not item.get("filename"):
                    continue
                ext = Path(str(item["filename"])).suffix.lower()
                is_output = item.get("type", "output") == "output"
                if is_video_ext(ext):
                    rank = 0 if is_output else 1
                elif ext == ".gif":
                    rank = 2 if is_output else 3
                elif is_output:
                    rank = 4
                else:
                    rank = 5
                candidates.append((rank, item))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0])
    return candidates[0][1]


def http_json(url: str, data: dict[str, Any] | None = None, timeout: int = 30) -> Any:
    if data is not None:
        raw = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            url, data=raw, headers={"Content-Type": "application/json"}, method="POST"
        )
    else:
        req = urllib.request.Request(url, method="GET")
    with _OPENER.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_status(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    c = cfg or load_config()
    comfy_url = c["comfy_url"]
    result: dict[str, Any] = {
        "online": False,
        "comfy_url": comfy_url,
        "auto_start": bool(c.get("comfy_auto_start")),
        "gallery_dir": str(get_gallery_dir(c)),
        "queue_running": 0,
        "queue_pending": 0,
        "device": "",
        "vram_free_gb": None,
        "vram_total_gb": None,
    }
    try:
        stats = http_json(f"{comfy_url}/system_stats", timeout=1.5)
        result["online"] = True
        devices = stats.get("devices", [])
        if devices:
            dev = devices[0]
            result["device"] = dev.get("name", "")
            vtot = dev.get("vram_total")
            vfree = dev.get("vram_free")
            if vtot:
                result["vram_total_gb"] = round(vtot / (1024**3), 2)
            if vfree is not None:
                result["vram_free_gb"] = round(vfree / (1024**3), 2)
        queue = http_json(f"{comfy_url}/queue", timeout=3)
        result["queue_running"] = len(queue.get("queue_running", []))
        result["queue_pending"] = len(queue.get("queue_pending", []))
    except Exception as e:
        result["error"] = str(e)
    return result


def ensure_comfy_running(cfg: dict[str, Any] | None = None, wait_sec: int = 90) -> None:
    c = cfg or load_config()
    if check_status(c)["online"]:
        return
    if not c.get("comfy_auto_start"):
        raise RuntimeError(
            f"本地 ComfyUI 未运行（{c['comfy_url']}）。请先启动 ComfyUI，或在网页控制台「设置」中开启并配置 ComfyUI 自动拉起路径。"
        )
    root_str = str(c.get("comfy_root", "")).strip()
    if not root_str:
        raise RuntimeError("已开启自动拉起，但尚未填写 ComfyUI 根目录（comfy_root）")
    comfy_root = Path(root_str).expanduser().resolve()

    # Locate Python executable and main.py (supports Windows portable & standard venv installs)
    candidates = [
        (comfy_root / "python_embeded" / "python.exe", comfy_root / "ComfyUI" / "main.py"),
        (comfy_root / "venv" / "Scripts" / "python.exe", comfy_root / "main.py"),
        (comfy_root / ".venv" / "Scripts" / "python.exe", comfy_root / "main.py"),
        (comfy_root / "venv" / "bin" / "python", comfy_root / "main.py"),
        (Path(sys.executable), comfy_root / "main.py"),
        (Path(sys.executable), comfy_root / "ComfyUI" / "main.py"),
    ]
    py_exe: Path | None = None
    main_py: Path | None = None
    for p_cand, m_cand in candidates:
        if p_cand.is_file() and m_cand.is_file():
            py_exe, main_py = p_cand, m_cand
            break
    if not py_exe or not main_py:
        raise RuntimeError(f"在 {comfy_root} 下未找到 ComfyUI 的 main.py 与对应 Python 解释器")

    extra_args = shlex.split(str(c.get("comfy_start_args", "") or ""), posix=(sys.platform != "win32"))
    cmd = [str(py_exe), "-s", str(main_py), *extra_args]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    log_dir = get_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_out = open(log_dir / "comfyui.out.log", "ab")
    log_err = open(log_dir / "comfyui.err.log", "ab")
    try:
        kwargs: dict[str, Any] = {
            "cwd": str(comfy_root),
            "env": env,
            "stdout": log_out,
            "stderr": log_err,
            "close_fds": True,
        }
        if sys.platform == "win32":
            base_flags = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            try:
                subprocess.Popen(
                    cmd,
                    creationflags=base_flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000),
                    **kwargs,
                )
            except OSError:
                subprocess.Popen(cmd, creationflags=base_flags, **kwargs)
        else:
            subprocess.Popen(cmd, start_new_session=True, **kwargs)
    finally:
        log_out.close()
        log_err.close()

    deadline = time.time() + wait_sec
    while time.time() < deadline:
        time.sleep(2.0)
        if check_status(c)["online"]:
            return
    raise TimeoutError(f"已尝试后台拉起 ComfyUI，但 {wait_sec} 秒内未在 {c['comfy_url']} 收到响应")


def _extract_choice_list(obj_info: dict[str, Any], node_name: str, field_name: str) -> list[str]:
    node = obj_info.get(node_name, {})
    req = node.get("input", {}).get("required", {})
    spec = req.get(field_name)
    if isinstance(spec, list) and spec and isinstance(spec[0], list):
        return [str(x) for x in spec[0]]
    return []


def discover_assets(cfg: dict[str, Any] | None = None, force: bool = False, online_hint: bool | None = None) -> dict[str, Any]:
    now = time.time()
    if not force and _ASSET_CACHE["data"] is not None and now - _ASSET_CACHE["ts"] < 60:
        cached = dict(_ASSET_CACHE["data"])
        cached["workflows"] = list_workflows()
        return cached

    c = cfg or load_config()
    comfy_url = c["comfy_url"]
    assets: dict[str, Any] = {
        "online": False,
        "checkpoints": [],
        "unets": [],
        "clips": [],
        "clip_types": ["lumina2", "flux", "sd3", "stable_diffusion", "qwen_image"],
        "vaes": [],
        "loras": [],
        "samplers": ["euler", "euler_ancestral", "dpmpp_2m", "res_multistep"],
        "schedulers": ["simple", "normal", "karras", "sgm_uniform", "beta"],
        "workflows": list_workflows(),
    }
    if online_hint is False:
        _ASSET_CACHE["ts"] = now
        _ASSET_CACHE["data"] = assets
        return assets
    if online_hint is None and not check_status(c)["online"]:
        _ASSET_CACHE["ts"] = now
        _ASSET_CACHE["data"] = assets
        return assets
    try:
        nodes = [
            "CheckpointLoaderSimple",
            "UNETLoader",
            "CLIPLoader",
            "VAELoader",
            "LoraLoaderModelOnly",
            "LoraLoader",
            "KSampler",
        ]
        info: dict[str, Any] = {}
        for n in nodes:
            try:
                part = http_json(f"{comfy_url}/object_info/{n}", timeout=5)
                if isinstance(part, dict):
                    info.update(part)
            except Exception:
                continue
        if info:
            assets["online"] = True
            assets["checkpoints"] = _extract_choice_list(info, "CheckpointLoaderSimple", "ckpt_name")
            assets["unets"] = _extract_choice_list(info, "UNETLoader", "unet_name")
            assets["clips"] = _extract_choice_list(info, "CLIPLoader", "clip_name")
            ctypes = _extract_choice_list(info, "CLIPLoader", "type")
            if ctypes:
                assets["clip_types"] = ctypes
            assets["vaes"] = _extract_choice_list(info, "VAELoader", "vae_name")
            loras = _extract_choice_list(info, "LoraLoaderModelOnly", "lora_name")
            if not loras:
                loras = _extract_choice_list(info, "LoraLoader", "lora_name")
            assets["loras"] = loras
            samplers = _extract_choice_list(info, "KSampler", "sampler_name")
            if samplers:
                assets["samplers"] = samplers
            schedulers = _extract_choice_list(info, "KSampler", "scheduler")
            if schedulers:
                assets["schedulers"] = schedulers
    except Exception:
        pass

    _ASSET_CACHE["ts"] = now
    _ASSET_CACHE["data"] = assets
    return assets


def upload_image_bytes(comfy_url: str, filename: str, data: bytes) -> str:
    boundary = f"----ComfyCanvasBoundary{random.randint(100000, 999999)}"
    ext = Path(filename).suffix.lower()
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(ext, "application/octet-stream")
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{Path(filename).name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode("utf-8") + data + (
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="overwrite"\r\n\r\n'
        f"true\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{comfy_url}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with _OPENER.open(req, timeout=30) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    name = res.get("name")
    if not name:
        raise RuntimeError(f"上传参考图到 ComfyUI 失败：{res}")
    return str(name)


def resolve_image_file(image_path: str, cfg: dict[str, Any] | None = None) -> Path:
    c = cfg or load_config()
    raw = str(image_path or "").strip().strip('"').strip("'")
    if not raw:
        raise ValueError("参考图路径不能为空")
    p = Path(raw).expanduser()
    if p.is_absolute() and p.is_file():
        return p
    candidates = [
        get_data_dir() / raw,
        get_gallery_dir(c) / raw,
        REPO_ROOT / raw,
    ]
    for eg in get_extra_galleries(c):
        candidates.append(Path(eg["path"]).expanduser() / raw)
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"找不到参考图：{image_path}")


def generate_image(
    *,
    prompt: str,
    negative_prompt: str | None = None,
    workflow: str | None = None,
    preset: str | None = None,
    checkpoint: str | None = None,
    unet: str | None = None,
    clip: str | None = None,
    clip_type: str | None = None,
    vae: str | None = None,
    width: int | None = None,
    height: int | None = None,
    seed: int | None = None,
    steps: int | None = None,
    cfg_scale: float | None = None,
    sampler_name: str | None = None,
    scheduler: str | None = None,
    lora: str = "",
    lora_strength: float = 0.85,
    loras: list[dict[str, Any]] | None = None,
    upscale: float = 1.0,
    upscale_denoise: float = 0.35,
    image_path: str = "",
    image_bytes: bytes | None = None,
    image_filename: str = "input.png",
    denoise: float = 0.65,
    keep_workflow_params: bool = False,
    timeout_sec: int = 300,
) -> dict[str, Any]:
    if not prompt or not str(prompt).strip():
        raise ValueError("prompt 不能为空")

    c = load_config()
    ensure_comfy_running(c)

    # Apply style preset if requested
    chosen_wf = (workflow or "").strip() or str(c.get("default_workflow", "sdxl_standard"))
    lora_chain: list[tuple[str, float]] = []
    preset_steps = steps
    preset_cfg = cfg_scale
    preset_upscale = float(upscale or 1.0)
    preset_up_denoise = float(upscale_denoise or 0.35)

    if preset:
        for sp in c.get("style_presets", []):
            if isinstance(sp, dict) and sp.get("id") == preset:
                if sp.get("workflow") and not workflow:
                    chosen_wf = str(sp["workflow"])
                if sp.get("steps") is not None and preset_steps is None:
                    preset_steps = int(sp["steps"])
                if sp.get("cfg") is not None and preset_cfg is None:
                    preset_cfg = float(sp["cfg"])
                if sp.get("upscale") and preset_upscale <= 1.01:
                    preset_upscale = float(sp["upscale"])
                if sp.get("upscale_denoise"):
                    preset_up_denoise = float(sp["upscale_denoise"])
                for item in sp.get("loras", []) or []:
                    if isinstance(item, dict) and item.get("name"):
                        lora_chain.append((str(item["name"]), float(item.get("strength", 0.85))))
                break

    if lora:
        lora_chain.append((str(lora), float(lora_strength)))
    if loras:
        for item in loras:
            if isinstance(item, dict) and item.get("name"):
                lora_chain.append((str(item["name"]), float(item.get("strength", 0.85))))

    actual_w = max(256, min(2048, int(width or c.get("default_width", 1024))))
    actual_h = max(256, min(2048, int(height or c.get("default_height", 1024))))
    actual_seed = int(seed) if seed is not None else random.randint(1, 2**31 - 1)
    actual_steps = max(4, min(60, int(preset_steps if preset_steps is not None else c.get("default_steps", 20))))
    actual_cfg = float(preset_cfg if preset_cfg is not None else c.get("default_cfg", 5.5))
    actual_sampler = (sampler_name or str(c.get("default_sampler", "euler"))).strip()
    actual_scheduler = (scheduler or str(c.get("default_scheduler", "simple"))).strip()
    actual_neg = negative_prompt if negative_prompt is not None else str(c.get("default_negative_prompt", ""))

    # Auto-fallback to first installed model if user didn't configure one yet (skip for custom workflows)
    is_custom_wf = chosen_wf.startswith("custom:")
    assets = discover_assets(c) if not is_custom_wf else {"checkpoints": [], "unets": [], "clips": [], "vaes": []}
    actual_ckpt = (checkpoint or str(c.get("default_checkpoint", ""))).strip()
    if not actual_ckpt and assets["checkpoints"]:
        actual_ckpt = assets["checkpoints"][0]
    actual_unet = (unet or str(c.get("default_unet", ""))).strip()
    if not actual_unet and assets["unets"]:
        actual_unet = assets["unets"][0]
    actual_clip = (clip or str(c.get("default_clip", ""))).strip()
    if not actual_clip and assets["clips"]:
        actual_clip = assets["clips"][0]
    actual_vae = (vae or str(c.get("default_vae", ""))).strip()
    if not actual_vae and assets["vaes"]:
        actual_vae = assets["vaes"][0]
    actual_clip_type = (clip_type or str(c.get("default_clip_type", "lumina2"))).strip()

    uploaded_name = ""
    if image_bytes:
        uploaded_name = upload_image_bytes(c["comfy_url"], image_filename or "input.png", image_bytes)
    elif image_path:
        src = resolve_image_file(image_path, c)
        uploaded_name = upload_image_bytes(c["comfy_url"], src.name, src.read_bytes())

    if is_custom_wf:
        wf_obj = build_custom_workflow(
            chosen_wf.split(":", 1)[1],
            prompt=prompt,
            negative_prompt=negative_prompt if (keep_workflow_params or negative_prompt is not None) else None,
            width=None if (keep_workflow_params or width is None) else actual_w,
            height=None if (keep_workflow_params or height is None) else actual_h,
            seed=actual_seed,
            steps=None if (keep_workflow_params or preset_steps is None) else actual_steps,
            cfg_scale=None if (keep_workflow_params or preset_cfg is None) else actual_cfg,
            uploaded_image=uploaded_name,
            denoise=denoise,
            default_width=actual_w,
            default_height=actual_h,
            default_steps=actual_steps,
            default_cfg=actual_cfg,
        )
    elif chosen_wf == "flux_unet":
        wf_obj = build_flux_unet_workflow(
            unet=actual_unet,
            clip=actual_clip,
            clip_type=actual_clip_type,
            vae=actual_vae,
            prompt=prompt,
            negative_prompt=actual_neg,
            width=actual_w,
            height=actual_h,
            seed=actual_seed,
            steps=actual_steps,
            cfg_scale=actual_cfg,
            sampler_name=actual_sampler,
            scheduler=actual_scheduler,
            loras=lora_chain,
            uploaded_image=uploaded_name,
            denoise=denoise,
            upscale=preset_upscale,
            upscale_denoise=preset_up_denoise,
        )
    else:
        wf_obj = build_sdxl_workflow(
            checkpoint=actual_ckpt,
            prompt=prompt,
            negative_prompt=actual_neg,
            width=actual_w,
            height=actual_h,
            seed=actual_seed,
            steps=actual_steps,
            cfg_scale=actual_cfg,
            sampler_name=actual_sampler,
            scheduler=actual_scheduler,
            loras=lora_chain,
            uploaded_image=uploaded_name,
            denoise=denoise,
            upscale=preset_upscale,
            upscale_denoise=preset_up_denoise,
        )

    t0 = time.time()
    effective_timeout = max(int(timeout_sec or 300), 900 if chosen_wf.startswith("custom:") else 300)
    res = http_json(f"{c['comfy_url']}/prompt", {"prompt": wf_obj})
    prompt_id = res.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI 拒绝了任务：{res}")

    deadline = t0 + effective_timeout
    media_info = None
    completed = False
    while time.time() < deadline:
        time.sleep(0.8)
        hist = http_json(f"{c['comfy_url']}/history/{prompt_id}")
        if prompt_id in hist:
            completed = True
            entry = hist[prompt_id]
            status_obj = entry.get("status", {})
            if status_obj.get("status_str") == "error":
                raise RuntimeError(f"ComfyUI 执行出错：{json.dumps(status_obj, ensure_ascii=False)}")
            outputs = entry.get("outputs", {})
            media_info = _pick_best_output(outputs)
            break

    if not media_info:
        if completed:
            raise RuntimeError(
                "ComfyUI 已执行完成，但未在输出节点中找到图片或视频文件（请检查工作流是否包含 SaveImage / SaveVideo / VHS_VideoCombine 等保存节点）"
            )
        raise TimeoutError(f"生成超时（>{effective_timeout}s，prompt_id={prompt_id}）")

    params = urllib.parse.urlencode({
        "filename": media_info["filename"],
        "subfolder": media_info.get("subfolder", ""),
        "type": media_info.get("type", "output"),
    })
    with _OPENER.open(f"{c['comfy_url']}/view?{params}", timeout=120) as resp:
        media_bytes = resp.read()

    orig_ext = Path(media_info["filename"]).suffix.lower()
    out_ext = orig_ext if orig_ext in MEDIA_EXTS else ".png"
    media_type = "video" if is_video_ext(out_ext) else "image"

    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    last_draw = data_dir / (f"last_draw{out_ext}" if media_type == "video" else "last_draw.png")
    last_draw.write_bytes(media_bytes)

    gal_dir = get_gallery_dir(c)
    gal_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_name = f"canvas_{ts}_{actual_seed}{out_ext}"
    out_file = gal_dir / out_name
    out_file.write_bytes(media_bytes)

    elapsed = round(time.time() - t0, 1)
    meta = {
        "filename": out_name,
        "media_type": media_type,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": elapsed,
        "workflow": chosen_wf,
        "checkpoint": actual_ckpt if chosen_wf == "sdxl_standard" else "",
        "unet": actual_unet if chosen_wf == "flux_unet" else "",
        "mode": "img2img" if uploaded_name else "txt2img",
        "prompt": prompt,
        "negative_prompt": actual_neg,
        "width": actual_w,
        "height": actual_h,
        "seed": actual_seed,
        "steps": actual_steps,
        "cfg": actual_cfg,
        "sampler": actual_sampler,
        "scheduler": actual_scheduler,
        "loras": [{"name": n, "strength": s} for n, s in lora_chain],
        "upscale": preset_upscale,
        "preset": preset or "",
    }
    meta_file = gal_dir / f"{out_file.stem}.meta.json"
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "filename": out_name,
        "media_type": media_type,
        "file_path": str(out_file),
        "last_draw_path": str(last_draw),
        "comfy_filename": media_info["filename"],
        "elapsed_sec": elapsed,
        "seed": actual_seed,
        "meta": meta,
    }


def _resolve_gallery_source(source: str, cfg: dict[str, Any]) -> list[tuple[str, str, Path]]:
    src = (source or "main").strip().lower()
    sources: list[tuple[str, str, Path]] = []
    if src in ("main", "all"):
        sources.append(("main", "主画库", get_gallery_dir(cfg)))
    for eg in get_extra_galleries(cfg):
        if src in ("all", eg["id"].lower()):
            sources.append((eg["id"], eg["label"], Path(eg["path"]).expanduser()))
    return sources


def list_gallery(source: str = "main", limit: int = 30) -> list[dict[str, Any]]:
    c = load_config()
    cap = max(1, min(200, int(limit or 30)))
    items: list[tuple[float, dict[str, Any]]] = []
    for gid, label, gdir in _resolve_gallery_source(source, c):
        if not gdir.is_dir():
            continue
        for f in gdir.iterdir():
            if not f.is_file() or f.suffix.lower() not in MEDIA_EXTS:
                continue
            mtime = f.stat().st_mtime
            meta_path = gdir / f"{f.stem}.meta.json"
            meta = None
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except Exception:
                    meta = None
            items.append((
                mtime,
                {
                    "source": gid,
                    "source_label": label,
                    "name": f.name,
                    "media_type": "video" if is_video_ext(f.suffix) else "image",
                    "path": str(f),
                    "size_kb": round(f.stat().st_size / 1024, 1),
                    "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)),
                    "meta": meta,
                },
            ))
    items.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in items[:cap]]


def get_gallery_file(source: str, filename: str) -> Path:
    if not filename or any(sep in filename for sep in ("/", "\\", "..")):
        raise ValueError("非法的文件名")
    c = load_config()
    for _, _, gdir in _resolve_gallery_source(source, c):
        cand = gdir / filename
        if cand.is_file() and cand.suffix.lower() in MEDIA_EXTS:
            return cand
    raise FileNotFoundError(f"在画库 {source} 中找不到 {filename}")


def read_image_base64(img_path: Path, max_side: int = 1024) -> tuple[str, str]:
    raw = img_path.read_bytes()
    ext = img_path.suffix.lower()
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(ext, "image/png")
    try:
        from PIL import Image
        import io

        im = Image.open(io.BytesIO(raw))
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="WEBP", quality=85)
        return base64.b64encode(buf.getvalue()).decode("ascii"), "image/webp"
    except Exception:
        return base64.b64encode(raw).decode("ascii"), mime


def make_thumbnail_bytes(img_path: Path, max_side: int = 360) -> tuple[bytes, str]:
    """Generate WebP thumbnail if Pillow is installed, otherwise gracefully return original."""
    ext = img_path.suffix.lower()
    if is_video_ext(ext) or ext == ".gif":
        return img_path.read_bytes(), MEDIA_MIME.get(ext, "application/octet-stream")
    try:
        from PIL import Image
        import io

        cache_dir = get_data_dir() / ".thumb_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        stat = img_path.stat()
        path_hash = hashlib.md5(str(img_path.resolve()).encode("utf-8")).hexdigest()[:10]
        key = f"{path_hash}_{img_path.stem}_{int(stat.st_mtime)}_{max_side}.webp"
        cached = cache_dir / key
        if cached.is_file():
            return cached.read_bytes(), "image/webp"
        im = Image.open(img_path)
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, format="WEBP", quality=82)
        out = buf.getvalue()
        cached.write_bytes(out)
        return out, "image/webp"
    except Exception:
        ext = img_path.suffix.lower()
        mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }.get(ext, "image/png")
        return img_path.read_bytes(), mime


def generate_client_configs() -> dict[str, Any]:
    """Generate ready-to-paste config snippets for major AI clients."""
    mcp_script = str((REPO_ROOT / "mcp-server" / "server.py").resolve())
    python_cmd = sys.executable or "python"
    data_dir = str(get_data_dir())
    whalelife_dir = str((REPO_ROOT / "whalelife-plugin").resolve())

    mcp_entry = {
        "command": python_cmd,
        "args": [mcp_script],
        "env": {
            "COMFY_CANVAS_DATA_DIR": data_dir,
        },
    }
    return {
        "mcp_standard_json": json.dumps({"mcpServers": {"comfy-canvas": mcp_entry}}, ensure_ascii=False, indent=2),
        "claude_code_cli": f'claude mcp add comfy-canvas -- "{python_cmd}" "{mcp_script}"',
        "whalelife_plugin_dir": whalelife_dir,
        "skill_path": str((REPO_ROOT / "skills" / "comfy-agent-canvas" / "SKILL.md").resolve()),
    }
