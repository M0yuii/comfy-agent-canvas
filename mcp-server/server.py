"""Universal stdio MCP Server for comfy-agent-canvas (zero third-party dependencies)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core import __version__
from core.config import load_config
from core.engine import (
    check_status,
    discover_assets,
    generate_image,
    get_gallery_file,
    is_video_ext,
    list_gallery,
    read_image_base64,
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "canvas_draw",
        "description": (
            "调用本地 ComfyUI 极简画板生成或修改图片（支持文生图、图生图、多 LoRA 叠加、一键风格配方与 2K 放大精修）。"
            "生成的图片会自动归档到主人与 AI 共享的本地画库，并在支持多模态时返回预览图。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "正向画面描述提示词（建议英文自然语言或标签，支持结合 canvas_list_models 里的角色词）",
                },
                "negative_prompt": {"type": "string", "description": "可选：反向提示词，留空使用全局默认"},
                "workflow": {
                    "type": "string",
                    "description": "可选：工作流 ID（如 sdxl_standard、flux_unet 或 custom:<名称>），留空用默认工作流",
                },
                "preset": {"type": "string", "description": "可选：一键画风配方 ID（通过 canvas_list_models 查看）"},
                "checkpoint": {"type": "string", "description": "可选：临时指定本地 Checkpoint 文件名"},
                "width": {"type": "integer", "description": "图片/视频宽度（256~2048），自定义工作流留空则保留工作流默认尺寸"},
                "height": {"type": "integer", "description": "图片/视频高度（256~2048），自定义工作流留空则保留工作流默认尺寸"},
                "steps": {"type": "integer", "description": "采样步数（可选）"},
                "cfg": {"type": "number", "description": "CFG 提示词相关性（可选）"},
                "seed": {"type": "integer", "description": "随机种子（可选，留空自动随机）"},
                "lora": {"type": "string", "description": "可选：单张 LoRA 文件名"},
                "lora_strength": {"type": "number", "description": "单张 LoRA 强度，默认 0.85", "default": 0.85},
                "loras": {
                    "type": "array",
                    "description": "可选：多张 LoRA 叠加列表，每项包含 name 和 strength",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "strength": {"type": "number", "default": 0.85},
                        },
                        "required": ["name"],
                    },
                },
                "upscale": {
                    "type": "number",
                    "description": "可选：高清放大重绘倍数（如 1.5，默认 1.0 不放大，自动限制长边不超过 2048 保护显存）",
                    "default": 1.0,
                },
                "upscale_denoise": {"type": "number", "description": "放大重绘幅度（0.15~0.65，默认 0.35）", "default": 0.35},
                "image_path": {
                    "type": "string",
                    "description": "可选：参考图路径或共享画库文件名，填写后自动进入图生图/改图模式",
                },
                "denoise": {
                    "type": "number",
                    "description": "图生图重绘幅度（0.05~1.0，默认 0.65，越小越接近原图；视频工作流会自动保持原设）",
                    "default": 0.65,
                },
                "keep_workflow_params": {
                    "type": "boolean",
                    "description": "自定义工作流下是否保留工作流自带的尺寸/步数/CFG（视频/特化工作流建议 true）",
                    "default": False,
                },
                "return_preview": {
                    "type": "boolean",
                    "description": "是否在工具结果中附带缩略预览图供 AI 直接视觉验收（默认 true）",
                    "default": True,
                },
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "canvas_list_models",
        "description": "查询本地 ComfyUI 已安装的 Checkpoint / UNET / LoRA、可用工作流，以及主人配置的角色预设与风格配方。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "refresh": {
                    "type": "boolean",
                    "description": "是否强制重新向 ComfyUI 拉取最新模型列表（默认 false）",
                    "default": False,
                },
            },
        },
    },
    {
        "name": "canvas_gallery",
        "description": "浏览主人与 AI 共享的画库（或只读伙伴画库），支持列出近期作品（action=list）或查看单张作品原图与生成参数（action=pick）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "pick"],
                    "description": "list 列出最近作品；pick 查看指定图片和参数",
                    "default": "list",
                },
                "source": {
                    "type": "string",
                    "description": "画库来源：main（主画库，默认）、all（全部）或配置中的额外画库 ID",
                    "default": "main",
                },
                "filename": {"type": "string", "description": "action=pick 时必填的图片文件名"},
                "limit": {"type": "integer", "description": "action=list 最多返回数量，默认 15", "default": 15},
            },
        },
    },
    {
        "name": "canvas_status",
        "description": "检查本地 ComfyUI 在线状态、显卡显存余量与当前出图队列。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def send_msg(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "canvas_status":
        st = check_status()
        return {"content": [{"type": "text", "text": json.dumps(st, ensure_ascii=False, indent=2)}]}

    if name == "canvas_list_models":
        cfg = load_config()
        assets = discover_assets(cfg, force=bool(args.get("refresh")))
        summary = {
            "online": assets["online"],
            "default_workflow": cfg.get("default_workflow"),
            "workflows": assets["workflows"],
            "checkpoints": assets["checkpoints"][:60],
            "unets": assets["unets"][:60],
            "loras": assets["loras"][:80],
            "character_presets": cfg.get("character_presets", []),
            "style_presets": cfg.get("style_presets", []),
        }
        return {"content": [{"type": "text", "text": json.dumps(summary, ensure_ascii=False, indent=2)}]}

    if name == "canvas_gallery":
        action = str(args.get("action", "list") or "list").strip().lower()
        source = str(args.get("source", "main") or "main").strip()
        if action == "pick":
            fname = str(args.get("filename", "") or "").strip()
            p = get_gallery_file(source, fname)
            meta_file = p.parent / f"{p.stem}.meta.json"
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else None
            media_type = "video" if is_video_ext(p.suffix) else "image"
            info = {
                "ok": True,
                "source": source,
                "filename": p.name,
                "media_type": media_type,
                "path": str(p),
                "meta": meta,
            }
            blocks: list[dict[str, Any]] = [{"type": "text", "text": json.dumps(info, ensure_ascii=False, indent=2)}]
            if media_type == "image":
                b64, mime = read_image_base64(p, max_side=1024)
                blocks.append({"type": "image", "data": b64, "mimeType": mime})
            return {"content": blocks}
        items = list_gallery(source=source, limit=int(args.get("limit", 15) or 15))
        compact = [
            {
                "source": it["source"],
                "name": it["name"],
                "media_type": it.get("media_type", "image"),
                "mtime": it["mtime"],
                "size_kb": it["size_kb"],
                "prompt": (it["meta"] or {}).get("prompt", "")[:140],
                "seed": (it["meta"] or {}).get("seed"),
            }
            for it in items
        ]
        return {"content": [{"type": "text", "text": json.dumps({"count": len(compact), "items": compact}, ensure_ascii=False, indent=2)}]}

    if name == "canvas_draw":
        res = generate_image(
            prompt=str(args["prompt"]),
            negative_prompt=args.get("negative_prompt"),
            workflow=args.get("workflow"),
            preset=args.get("preset"),
            checkpoint=args.get("checkpoint"),
            width=args.get("width"),
            height=args.get("height"),
            seed=args.get("seed"),
            steps=args.get("steps"),
            cfg_scale=args.get("cfg"),
            lora=str(args.get("lora", "") or ""),
            lora_strength=float(args.get("lora_strength", 0.85)),
            loras=args.get("loras"),
            upscale=float(args.get("upscale", 1.0)),
            upscale_denoise=float(args.get("upscale_denoise", 0.35)),
            image_path=str(args.get("image_path", "") or ""),
            denoise=float(args.get("denoise", 0.65)),
            keep_workflow_params=bool(args.get("keep_workflow_params", False)),
        )
        is_video = res.get("media_type") == "video"
        label = "视频生成完成" if is_video else "画图完成"
        blocks = [
            {
                "type": "text",
                "text": (
                    f"{label}！耗时 {res['elapsed_sec']}s，种子 {res['seed']}。\n"
                    f"媒体类型：{res.get('media_type', 'image')}\n"
                    f"画库归档路径：{res['file_path']}\n"
                    f"最新预览路径：{res['last_draw_path']}"
                ),
            }
        ]
        if not is_video and args.get("return_preview", True) is not False:
            b64, mime = read_image_base64(Path(res["file_path"]), max_side=1024)
            blocks.append({"type": "image", "data": b64, "mimeType": mime})
        return {"content": blocks}

    raise KeyError(f"Unknown tool: {name}")


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        req_id = req.get("id")
        method = req.get("method", "")

        if method == "initialize":
            send_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "comfy-agent-canvas", "version": __version__},
                },
            })
        elif method == "notifications/initialized":
            continue
        elif method == "ping":
            send_msg({"jsonrpc": "2.0", "id": req_id, "result": {}})
        elif method == "tools/list":
            send_msg({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            params = req.get("params", {}) or {}
            name = str(params.get("name", ""))
            args = params.get("arguments", {}) or {}
            try:
                result = handle_tool_call(name, args)
                send_msg({"jsonrpc": "2.0", "id": req_id, "result": result})
            except KeyError as e:
                send_msg({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": str(e)}})
            except Exception as e:
                send_msg({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": f"工具执行失败：{e}"}], "isError": True},
                })
        elif req_id is not None:
            send_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            })


if __name__ == "__main__":
    main()
