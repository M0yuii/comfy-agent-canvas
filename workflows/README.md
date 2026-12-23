# 自定义 ComfyUI API 工作流目录

把你从 ComfyUI 导出的 **API 格式 JSON**（在 ComfyUI 菜单中选择「工作流 → 导出 (API)」）放入此目录，或在网页控制台「⚙ 设置与 AI 接入」里直接粘贴导入，即可在画板与 AI 工具中立即使用。

## 两种参数注入方式

1. **零修改自动识别（推荐，支持生图与生视频）**
   - 直接把 ComfyUI 导出的原始 API JSON 放进来即可。
   - 引擎会自动定位 `KSampler` / `KSamplerAdvanced` / `SamplerCustomAdvanced` / `CFGGuider` / `WanVideoSampler`、对应的正/负向提示词节点（支持上游链路追踪）、尺寸潜空间节点（含 `EmptyHunyuanLatentVideo`、`EmptyLTXVLatentVideo`、`WanImageToVideo`、`WanVideoImageToVideoEncode`）与 `LoadImage / VHS_LoadImage`。
   - 视频工作流推荐在网页端勾选「保留工作流原设尺寸/步数/CFG」（或 MCP 传 `keep_workflow_params: true`），只替换提示词、种子与首帧参考图，不破坏原工作流的分辨率与高低噪双采样步数拆分；输出端同时兼容 `SaveVideo`、`VHS_VideoCombine`（MP4 / WebM / GIF）与 `SaveImage`。

2. **精准占位符模式（进阶）**
   - 如果你的工作流包含多个采样器或自定义节点，可以在 JSON 中手动写占位符：
     - `"{{prompt}}"`：正向提示词
     - `"{{negative_prompt}}"`：反向提示词
     - `"{{width}}"` / `"{{height}}"`：宽高（会自动替换成整数）
     - `"{{seed}}"` / `"{{steps}}"` / `"{{cfg}}"`：种子、步数、CFG
     - `"{{image}}"` / `"{{denoise}}"`：图生图上传后的图片名与重绘幅度
