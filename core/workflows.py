"""Workflow builders and custom ComfyUI API JSON adapter."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .config import WORKFLOWS_DIR

BUILTIN_WORKFLOWS = [
    {
        "id": "sdxl_standard",
        "name": "通用 Checkpoint 模式 (SDXL / Illustrious / Pony / SD1.5)",
        "kind": "builtin",
        "description": "最通用的一体化 Checkpoint 工作流，支持多 LoRA 叠加、图生图改图与 2K 放大精修。",
    },
    {
        "id": "flux_unet",
        "name": "分离式 UNET 模式 (Krea2 / Flux / Z-Image / Lumina)",
        "kind": "builtin",
        "description": "面向现代分离式扩散模型（UNET + CLIP + VAE），支持低步数极速出图、多 LoRA 链与 2K 精修。",
    },
]


def list_workflows() -> list[dict[str, str]]:
    items = [dict(w) for w in BUILTIN_WORKFLOWS]
    if WORKFLOWS_DIR.is_dir():
        for f in sorted(WORKFLOWS_DIR.glob("*.json")):
            if f.name.startswith("_"):
                continue
            items.append({
                "id": f"custom:{f.stem}",
                "name": f"自定义工作流 · {f.stem}",
                "kind": "custom",
                "description": f"从 workflows/{f.name} 加载的 ComfyUI API 工作流 JSON",
                "file": str(f),
            })
    return items


def save_custom_workflow(name: str, raw_json: str) -> dict[str, Any]:
    safe_stem = "".join(c for c in name.strip() if c.isalnum() or c in ("-", "_", ".")).strip(".")
    if not safe_stem:
        raise ValueError("工作流名称不能为空，且只能包含字母、数字、下划线或短横线")
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("无效的 ComfyUI API 工作流 JSON（需要是从 ComfyUI 导出的 API 格式对象）")
    # Basic sanity check: API format maps node_id -> {class_type, inputs}
    has_nodes = any(isinstance(v, dict) and "class_type" in v for v in parsed.values())
    if not has_nodes:
        raise ValueError("检测到这可能是网页画布格式而非 API 格式，请在 ComfyUI 里使用「导出 (API)」保存 JSON")
    WORKFLOWS_DIR.mkdir(parents=True, exist_ok=True)
    target = WORKFLOWS_DIR / f"{safe_stem}.json"
    target.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": f"custom:{safe_stem}", "file": str(target), "node_count": len(parsed)}


def build_sdxl_workflow(
    *,
    checkpoint: str,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    seed: int,
    steps: int,
    cfg_scale: float,
    sampler_name: str,
    scheduler: str,
    loras: list[tuple[str, float]],
    uploaded_image: str = "",
    denoise: float = 0.65,
    upscale: float = 1.0,
    upscale_denoise: float = 0.35,
) -> dict[str, Any]:
    if not checkpoint:
        raise ValueError("未指定 Checkpoint 模型，请先在网页端「设置」或参数中选择本地已安装的 Checkpoint")

    wf: dict[str, Any] = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": checkpoint},
        },
        "2": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["1", 1]},
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["1", 1]},
        },
        "4": {
            "class_type": "EmptyLatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg_scale,
                "sampler_name": sampler_name,
                "scheduler": scheduler,
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
            },
        },
        "6": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
        },
        "9": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "ComfyCanvas", "images": ["6", 0]},
        },
    }

    prev_model = ["1", 0]
    prev_clip = ["1", 1]
    for idx, (lname, lstr) in enumerate(loras):
        nid = str(20 + idx)
        wf[nid] = {
            "class_type": "LoraLoader",
            "inputs": {
                "lora_name": lname,
                "strength_model": lstr,
                "strength_clip": lstr,
                "model": prev_model,
                "clip": prev_clip,
            },
        }
        prev_model = [nid, 0]
        prev_clip = [nid, 1]
    wf["5"]["inputs"]["model"] = prev_model
    wf["2"]["inputs"]["clip"] = prev_clip
    wf["3"]["inputs"]["clip"] = prev_clip

    if uploaded_image:
        wf["101"] = {"class_type": "LoadImage", "inputs": {"image": uploaded_image}}
        wf["102"] = {
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["101", 0], "vae": ["1", 2]},
        }
        wf["5"]["inputs"]["latent_image"] = ["102", 0]
        wf["5"]["inputs"]["denoise"] = max(0.05, min(1.0, float(denoise)))

    _attach_upscale(
        wf=wf,
        image_ref=["6", 0],
        model_ref=prev_model,
        positive_ref=["2", 0],
        negative_ref=["3", 0],
        vae_ref=["1", 2],
        save_node_id="9",
        width=width,
        height=height,
        seed=seed,
        steps=steps,
        cfg_scale=cfg_scale,
        sampler_name=sampler_name,
        scheduler=scheduler,
        upscale=upscale,
        upscale_denoise=upscale_denoise,
    )
    return wf


def build_flux_unet_workflow(
    *,
    unet: str,
    clip: str,
    clip_type: str,
    vae: str,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    seed: int,
    steps: int,
    cfg_scale: float,
    sampler_name: str,
    scheduler: str,
    loras: list[tuple[str, float]],
    uploaded_image: str = "",
    denoise: float = 0.65,
    upscale: float = 1.0,
    upscale_denoise: float = 0.35,
) -> dict[str, Any]:
    if not unet or not clip or not vae:
        raise ValueError("分离式 UNET 模式需要先在设置中指定 UNET、CLIP 和 VAE 模型文件名")

    wf: dict[str, Any] = {
        "62": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip, "type": clip_type or "lumina2", "device": "default"},
        },
        "63": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae},
        },
        "66": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet, "weight_dtype": "default"},
        },
        "67": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["62", 0]},
        },
        "71": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["62", 0]},
        },
        "68": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "69": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"shift": 3, "model": ["66", 0]},
        },
        "70": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg_scale,
                "sampler_name": sampler_name,
                "scheduler": scheduler,
                "denoise": 1.0,
                "model": ["69", 0],
                "positive": ["67", 0],
                "negative": ["71", 0],
                "latent_image": ["68", 0],
            },
        },
        "65": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["70", 0], "vae": ["63", 0]},
        },
        "9": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "ComfyCanvas", "images": ["65", 0]},
        },
    }

    prev_model = ["66", 0]
    for idx, (lname, lstr) in enumerate(loras):
        nid = str(72 + idx)
        wf[nid] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "lora_name": lname,
                "strength_model": lstr,
                "model": prev_model,
            },
        }
        prev_model = [nid, 0]
    wf["69"]["inputs"]["model"] = prev_model

    if uploaded_image:
        wf["101"] = {"class_type": "LoadImage", "inputs": {"image": uploaded_image}}
        wf["102"] = {
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["101", 0], "vae": ["63", 0]},
        }
        wf["70"]["inputs"]["latent_image"] = ["102", 0]
        wf["70"]["inputs"]["denoise"] = max(0.05, min(1.0, float(denoise)))

    _attach_upscale(
        wf=wf,
        image_ref=["65", 0],
        model_ref=["69", 0],
        positive_ref=["67", 0],
        negative_ref=["71", 0],
        vae_ref=["63", 0],
        save_node_id="9",
        width=width,
        height=height,
        seed=seed,
        steps=max(4, min(12, steps)),
        cfg_scale=cfg_scale,
        sampler_name=sampler_name,
        scheduler=scheduler,
        upscale=upscale,
        upscale_denoise=upscale_denoise,
    )
    return wf


def _attach_upscale(
    *,
    wf: dict[str, Any],
    image_ref: list[Any],
    model_ref: list[Any],
    positive_ref: list[Any],
    negative_ref: list[Any],
    vae_ref: list[Any],
    save_node_id: str,
    width: int,
    height: int,
    seed: int,
    steps: int,
    cfg_scale: float,
    sampler_name: str,
    scheduler: str,
    upscale: float,
    upscale_denoise: float,
) -> None:
    scale_val = float(upscale or 1.0)
    if scale_val <= 1.01:
        return
    max_side = max(width, height, 1)
    safe_scale = min(scale_val, 2048.0 / max_side)
    if safe_scale <= 1.01:
        return
    wf["201"] = {
        "class_type": "ImageScaleBy",
        "inputs": {
            "image": image_ref,
            "upscale_method": "lanczos",
            "scale_by": round(safe_scale, 3),
        },
    }
    wf["202"] = {
        "class_type": "VAEEncode",
        "inputs": {"pixels": ["201", 0], "vae": vae_ref},
    }
    wf["203"] = {
        "class_type": "KSampler",
        "inputs": {
            "seed": int(seed) + 1,
            "steps": max(4, min(12, int(steps))),
            "cfg": cfg_scale,
            "sampler_name": sampler_name,
            "scheduler": scheduler,
            "denoise": max(0.15, min(0.65, float(upscale_denoise))),
            "model": model_ref,
            "positive": positive_ref,
            "negative": negative_ref,
            "latent_image": ["202", 0],
        },
    }
    wf["204"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["203", 0], "vae": vae_ref},
    }
    wf[save_node_id]["inputs"]["images"] = ["204", 0]


def _replace_placeholders(obj: Any, mapping: dict[str, Any]) -> Any:
    if isinstance(obj, str):
        if obj in mapping:
            return mapping[obj]
        out = obj
        for k, v in mapping.items():
            if k in out:
                out = out.replace(k, str(v))
        return out
    if isinstance(obj, list):
        return [_replace_placeholders(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: _replace_placeholders(v, mapping) for k, v in obj.items()}
    return obj


def build_custom_workflow(
    workflow_stem: str,
    *,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    seed: int,
    steps: int | None = None,
    cfg_scale: float | None = None,
    uploaded_image: str = "",
    denoise: float = 0.65,
) -> dict[str, Any]:
    wf_file = WORKFLOWS_DIR / f"{workflow_stem}.json"
    if not wf_file.is_file():
        raise FileNotFoundError(f"找不到自定义工作流文件：workflows/{workflow_stem}.json")
    raw_text = wf_file.read_text(encoding="utf-8")
    has_placeholders = "{{prompt}}" in raw_text
    wf = json.loads(raw_text)

    if has_placeholders:
        mapping = {
            "{{prompt}}": prompt,
            "{{negative_prompt}}": negative_prompt,
            "{{width}}": int(width),
            "{{height}}": int(height),
            "{{seed}}": int(seed),
            "{{steps}}": int(steps) if steps is not None else 20,
            "{{cfg}}": float(cfg_scale) if cfg_scale is not None else 5.5,
            "{{image}}": uploaded_image,
            "{{denoise}}": float(denoise),
        }
        return _replace_placeholders(wf, mapping)

    # Smart auto-detection for raw ComfyUI API exports
    wf = copy.deepcopy(wf)
    primary_sampler: dict[str, Any] | None = None
    for node in wf.values():
        if isinstance(node, dict) and node.get("class_type") in ("KSampler", "KSamplerAdvanced"):
            primary_sampler = node
            break

    pos_id: str | None = None
    neg_id: str | None = None
    if primary_sampler:
        inp = primary_sampler.get("inputs", {})
        if isinstance(inp.get("positive"), list) and inp["positive"]:
            pos_id = str(inp["positive"][0])
        if isinstance(inp.get("negative"), list) and inp["negative"]:
            neg_id = str(inp["negative"][0])
        if "seed" in inp:
            inp["seed"] = int(seed)
        if "noise_seed" in inp:
            inp["noise_seed"] = int(seed)
        if steps is not None and "steps" in inp:
            inp["steps"] = int(steps)
        if cfg_scale is not None and "cfg" in inp:
            inp["cfg"] = float(cfg_scale)
        if uploaded_image and "denoise" in inp:
            inp["denoise"] = max(0.05, min(1.0, float(denoise)))

    if pos_id and pos_id in wf and "text" in wf[pos_id].get("inputs", {}):
        wf[pos_id]["inputs"]["text"] = prompt
    else:
        for node in wf.values():
            if isinstance(node, dict) and node.get("class_type") == "CLIPTextEncode":
                node.setdefault("inputs", {})["text"] = prompt
                break

    if neg_id and neg_id in wf and "text" in wf[neg_id].get("inputs", {}):
        wf[neg_id]["inputs"]["text"] = negative_prompt

    for node in wf.values():
        if not isinstance(node, dict):
            continue
        ctype = node.get("class_type", "")
        inp = node.get("inputs", {})
        if ctype in ("EmptyLatentImage", "EmptySD3LatentImage", "EmptyFlux2LatentImage"):
            if "width" in inp:
                inp["width"] = int(width)
            if "height" in inp:
                inp["height"] = int(height)
        elif uploaded_image and ctype == "LoadImage":
            inp["image"] = uploaded_image

    return wf
