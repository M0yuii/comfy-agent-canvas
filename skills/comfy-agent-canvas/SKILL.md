---
name: comfy-agent-canvas
description: 使用本地 ComfyUI 极简画板（comfy-agent-canvas MCP）进行高质量文生图、图生图改图、多 LoRA 混搭与共享画库管理的最佳实践指南。
---

# Comfy Agent Canvas 使用指南

当你拥有 `comfy-agent-canvas`（`canvas_draw` / `canvas_list_models` / `canvas_gallery` / `canvas_status`）工具时，请遵循以下协作流程：

## 1. 首次画图先盘点家底
- 第一次收到画图请求，或不确定主人本地装了哪些大模型与画风 LoRA 时，先调用 `canvas_list_models` 获取：
  - 当前默认工作流（`sdxl_standard`、`flux_unet` 或 `custom:*`）
  - 本地已安装的 Checkpoint / UNET / LoRA 列表
  - 主人在网页端预设好的 `character_presets`（角色外貌词）与 `style_presets`（一键画风配方）
- **不要编造不存在的 LoRA 文件名**，严格从 `canvas_list_models` 返回的列表中挑选。

## 2. 构思高质量提示词
- 优先使用清晰自然的英文画面描述：主体外貌 → 动作表情 → 服装细节 → 场景光影 → 构图景别 → 画风氛围。
- 画主人配置好的角色/OC 时，直接复用 `character_presets` 中的外貌描述以保证画风与人设一致。
- 常用画幅建议：
  - 头像/方形：`1024 x 1024`
  - 电脑壁纸/横屏：`1344 x 768`
  - 手机壁纸/竖屏：`768 x 1344`
  - 常规插画：`1152 x 896`

## 3. 改图与视觉验收
- `canvas_draw` 默认会返回预览图，出图后可直接检查是否存在人物崩坏、手部异常或细节偏差；若局部需要微调，可复用 `seed` 或传入 `image_path` + `denoise`（推荐 `0.45 ~ 0.65`）进入图生图精修。
- 需要翻看历史作品或跨角色参考画库时，调用 `canvas_gallery(action="list")` 与 `canvas_gallery(action="pick", filename="...")`。
