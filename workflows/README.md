# 自定义 ComfyUI API 工作流目录

把你从 ComfyUI 导出的 **API 格式 JSON**（在 ComfyUI 菜单中选择「工作流 → 导出 (API)」）放入此目录，或在网页控制台「⚙ 设置与 AI 接入」里直接粘贴导入，即可在画板与 AI 工具中立即使用。

## 两种参数注入方式

1. **零修改自动识别（推荐）**
   - 直接把 ComfyUI 导出的原始 API JSON 放进来即可。
   - 引擎会自动定位主 `KSampler`、对应的正/负向 `CLIPTextEncode`、`EmptyLatentImage / EmptySD3LatentImage` 和 `LoadImage`，自动替换提示词、尺寸、步数、种子与参考图。

2. **精准占位符模式（进阶）**
   - 如果你的工作流包含多个采样器或自定义节点，可以在 JSON 中手动写占位符：
     - `"{{prompt}}"`：正向提示词
     - `"{{negative_prompt}}"`：反向提示词
     - `"{{width}}"` / `"{{height}}"`：宽高（会自动替换成整数）
     - `"{{seed}}"` / `"{{steps}}"` / `"{{cfg}}"`：种子、步数、CFG
     - `"{{image}}"` / `"{{denoise}}"`：图生图上传后的图片名与重绘幅度
