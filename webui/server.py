"""Zero-dependency local WebUI server for comfy-agent-canvas."""

from __future__ import annotations

import argparse
import base64
import json
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.config import get_extra_galleries, get_gallery_dir, load_config, save_config
from core.engine import (
    MEDIA_MIME,
    check_status,
    discover_assets,
    generate_client_configs,
    generate_image,
    get_gallery_file,
    is_video_ext,
    list_gallery,
    make_thumbnail_bytes,
)
from core.workflows import list_workflows, save_custom_workflow

WEBUI_DIR = Path(__file__).resolve().parent
INDEX_HTML = WEBUI_DIR / "index.html"


class CanvasHandler(BaseHTTPRequestHandler):
    server_version = "ComfyAgentCanvas/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output clean and concise
        sys.stderr.write(f"[WebUI] {self.address_string()} - {format % args}\n")

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, content_type: str, cache: str = "no-store") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _send_file_range(self, file_path: Path, content_type: str, cache: str = "public, max-age=3600") -> None:
        total = file_path.stat().st_size
        range_hdr = self.headers.get("Range", "").strip()
        start = 0
        end = max(0, total - 1)
        is_partial = False

        if range_hdr.startswith("bytes=") and total > 0:
            spec = range_hdr[len("bytes=") :].split(",", 1)[0].strip()
            if "-" in spec:
                s_part, e_part = spec.split("-", 1)
                try:
                    if s_part == "":
                        suffix = int(e_part)
                        start = max(0, total - suffix)
                        end = total - 1
                    else:
                        start = int(s_part)
                        end = int(e_part) if e_part else total - 1
                        end = min(end, total - 1)
                except ValueError:
                    start, end = 0, total - 1
                if start < 0 or start >= total or start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
                is_partial = True

        length = (end - start + 1) if total > 0 else 0
        self.send_response(HTTPStatus.PARTIAL_CONTENT if is_partial else HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if is_partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.send_header("Cache-Control", cache)
        self.end_headers()

        if length <= 0:
            return
        try:
            with file_path.open("rb") as fp:
                fp.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fp.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        if length > 30 * 1024 * 1024:
            raise ValueError("请求体过大（上限 30MB）")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path in ("/", "/index.html"):
                html = INDEX_HTML.read_bytes()
                self._send_bytes(html, "text/html; charset=utf-8")
                return

            if path == "/api/status":
                self._send_json({"ok": True, "status": check_status()})
                return

            if path == "/api/bootstrap":
                refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
                cfg = load_config()
                status = check_status(cfg)
                assets = discover_assets(cfg, force=refresh, online_hint=status["online"])
                self._send_json({
                    "ok": True,
                    "config": cfg,
                    "status": status,
                    "assets": assets,
                    "galleries": [{"id": "main", "label": "主画库"}]
                    + [{"id": g["id"], "label": g["label"]} for g in get_extra_galleries(cfg)],
                    "clients": generate_client_configs(),
                })
                return

            if path == "/api/gallery":
                source = qs.get("source", ["main"])[0]
                limit = int(qs.get("limit", ["40"])[0] or 40)
                items = list_gallery(source=source, limit=limit)
                for it in items:
                    q_src = urllib.parse.quote(it["source"])
                    q_name = urllib.parse.quote(it["name"])
                    it["url"] = f"/api/image/{q_src}/{q_name}"
                self._send_json({"ok": True, "items": items})
                return

            if path.startswith("/api/image/"):
                parts = path[len("/api/image/") :].split("/", 1)
                if len(parts) != 2:
                    self._send_json({"ok": False, "error": "invalid image path"}, 400)
                    return
                source = urllib.parse.unquote(parts[0])
                filename = urllib.parse.unquote(parts[1])
                img_file = get_gallery_file(source, filename)
                ext = img_file.suffix.lower()
                mode = qs.get("mode", ["raw"])[0]
                if not is_video_ext(ext) and ext != ".gif" and mode == "thumb":
                    data, mime = make_thumbnail_bytes(img_file, max_side=360)
                    self._send_bytes(data, mime, cache="public, max-age=3600")
                elif not is_video_ext(ext) and ext != ".gif" and mode == "preview":
                    data, mime = make_thumbnail_bytes(img_file, max_side=1280)
                    self._send_bytes(data, mime, cache="public, max-age=3600")
                else:
                    mime = MEDIA_MIME.get(ext, "application/octet-stream")
                    self._send_file_range(img_file, mime, cache="public, max-age=3600")
                return

            self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)
        except FileNotFoundError as e:
            self._send_json({"ok": False, "error": str(e)}, HTTPStatus.NOT_FOUND)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()

            if path == "/api/config":
                updated = save_config(body)
                status = check_status(updated)
                assets = discover_assets(updated, force=True, online_hint=status["online"])
                self._send_json({
                    "ok": True,
                    "config": updated,
                    "status": status,
                    "assets": assets,
                    "clients": generate_client_configs(),
                })
                return

            if path == "/api/workflows/import":
                name = str(body.get("name", "")).strip()
                raw_json = body.get("workflow_json", "")
                if isinstance(raw_json, dict):
                    raw_json = json.dumps(raw_json, ensure_ascii=False)
                info = save_custom_workflow(name, str(raw_json))
                self._send_json({"ok": True, "imported": info, "workflows": list_workflows()})
                return

            if path == "/api/draw":
                img_bytes = None
                img_filename = str(body.get("image_filename", "input.png") or "input.png")
                img_b64 = str(body.get("image_base64", "") or "").strip()
                if img_b64:
                    if "," in img_b64:
                        img_b64 = img_b64.split(",", 1)[1]
                    img_bytes = base64.b64decode(img_b64)

                seed_raw = body.get("seed")
                seed_val = int(seed_raw) if seed_raw not in (None, "") else None
                steps_raw = body.get("steps")
                steps_val = int(steps_raw) if steps_raw not in (None, "") else None
                cfg_raw = body.get("cfg")
                cfg_val = float(cfg_raw) if cfg_raw not in (None, "") else None

                res = generate_image(
                    prompt=str(body.get("prompt", "")),
                    negative_prompt=body.get("negative_prompt"),
                    workflow=body.get("workflow"),
                    preset=body.get("preset") or None,
                    checkpoint=body.get("checkpoint") or None,
                    unet=body.get("unet") or None,
                    clip=body.get("clip") or None,
                    clip_type=body.get("clip_type") or None,
                    vae=body.get("vae") or None,
                    width=int(body["width"]) if body.get("width") else None,
                    height=int(body["height"]) if body.get("height") else None,
                    seed=seed_val,
                    steps=steps_val,
                    cfg_scale=cfg_val,
                    sampler_name=body.get("sampler") or None,
                    scheduler=body.get("scheduler") or None,
                    lora=str(body.get("lora", "") or ""),
                    lora_strength=float(body.get("lora_strength", 0.85)),
                    loras=body.get("loras"),
                    upscale=float(body.get("upscale", 1.0) or 1.0),
                    upscale_denoise=float(body.get("upscale_denoise", 0.35) or 0.35),
                    image_path=str(body.get("image_path", "") or ""),
                    image_bytes=img_bytes,
                    image_filename=img_filename,
                    denoise=float(body.get("denoise", 0.65) or 0.65),
                    keep_workflow_params=bool(body.get("keep_workflow_params", False)),
                )
                q_name = urllib.parse.quote(res["filename"])
                res["url"] = f"/api/image/main/{q_name}"
                self._send_json(res)
                return

            self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, HTTPStatus.BAD_REQUEST)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/gallery/"):
                filename = urllib.parse.unquote(path[len("/api/gallery/") :])
                if not filename or any(sep in filename for sep in ("/", "\\", "..")):
                    raise ValueError("非法的文件名")
                gal_dir = get_gallery_dir()
                target = gal_dir / filename
                if not target.is_file():
                    self._send_json({"ok": False, "error": "文件不存在"}, 404)
                    return
                target.unlink()
                meta_file = gal_dir / f"{target.stem}.meta.json"
                if meta_file.is_file():
                    meta_file.unlink()
                self._send_json({"ok": True, "deleted": filename})
                return
            self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, HTTPStatus.BAD_REQUEST)


def main() -> None:
    cfg = load_config()
    parser = argparse.ArgumentParser(description="Comfy Agent Canvas Local WebUI")
    parser.add_argument("--host", default=cfg.get("webui_host", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(cfg.get("webui_port", 7865)))
    parser.add_argument("--open", action="store_true", help="Open browser automatically")
    args = parser.parse_args()

    httpd = ThreadingHTTPServer((args.host, args.port), CanvasHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"✦ Comfy Agent Canvas WebUI running at {url}")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down WebUI...")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
