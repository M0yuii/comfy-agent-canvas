"""JSON CLI bridge used by WhaleLife plugin or shell integrations."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .config import load_config
from .engine import check_status, discover_assets, generate_image, get_gallery_file, list_gallery


def main() -> None:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "missing action"}, ensure_ascii=False))
        sys.exit(1)

    action = sys.argv[1].strip().lower()
    raw_payload = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
    args = json.loads(raw_payload) if raw_payload else {}

    try:
        if action == "status":
            out = {"ok": True, "status": check_status()}
        elif action == "models":
            c = load_config()
            assets = discover_assets(c, force=bool(args.get("refresh")))
            out = {
                "ok": True,
                "assets": assets,
                "character_presets": c.get("character_presets", []),
                "style_presets": c.get("style_presets", []),
            }
        elif action == "draw":
            out = generate_image(
                prompt=str(args.get("prompt", "")),
                negative_prompt=args.get("negative_prompt"),
                workflow=args.get("workflow"),
                preset=args.get("preset"),
                checkpoint=args.get("checkpoint"),
                unet=args.get("unet"),
                clip=args.get("clip"),
                clip_type=args.get("clip_type"),
                vae=args.get("vae"),
                width=args.get("width"),
                height=args.get("height"),
                seed=args.get("seed"),
                steps=args.get("steps"),
                cfg_scale=args.get("cfg"),
                sampler_name=args.get("sampler"),
                scheduler=args.get("scheduler"),
                lora=str(args.get("lora", "") or ""),
                lora_strength=float(args.get("lora_strength", 0.85)),
                loras=args.get("loras"),
                upscale=float(args.get("upscale", 1.0)),
                upscale_denoise=float(args.get("upscale_denoise", 0.35)),
                image_path=str(args.get("image_path", "") or ""),
                denoise=float(args.get("denoise", 0.65)),
                keep_workflow_params=bool(args.get("keep_workflow_params", False)),
            )
        elif action == "gallery_list":
            items = list_gallery(
                source=str(args.get("source", "main")),
                limit=int(args.get("limit", 20)),
            )
            out = {"ok": True, "items": items}
        elif action == "gallery_pick":
            p = get_gallery_file(str(args.get("source", "main")), str(args.get("filename", "")))
            meta_file = p.parent / f"{p.stem}.meta.json"
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else None
            out = {"ok": True, "path": str(p), "filename": p.name, "meta": meta}
        else:
            out = {"ok": False, "error": f"unknown action: {action}"}
    except Exception as e:
        out = {"ok": False, "error": str(e)}

    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
