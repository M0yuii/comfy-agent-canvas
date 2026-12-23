# ✦ Comfy Agent Canvas

**给主人和自家 AI 伴侣共用的零依赖本地 ComfyUI 极简画板套件**

既是一个**开箱即用的高颜值极简本地网页画板**（主人点点鼠标就能画图、叠 LoRA、改图、逛画廊），也是一个**通用 MCP Server + WhaleLife 插件 + Agent Skill**（兼容 Antigravity、Claude Desktop、Claude Code、Cursor、Trae、OpenClaw、Cherry Studio、WhaleLife 等几乎所有主流 AI 客户端）。

---

## 为什么做这个项目？

GitHub 上已有不少重型 ComfyUI MCP，适合折腾节点连线的高阶玩家；而 **Comfy Agent Canvas** 专注的是「**零配置、轻量化、主人与 AI 共用同一块画板和画库**」：

- **纯 Python 标准库零依赖**：只需 Python 3.10+，无需 `pip install` 一堆包（装了 Pillow 会自动启用 WebP 缩略图加速，没装也能零报错优雅运行）。
- **主人也能玩的极简网页控制台**：暗色星空玻璃界面，自动扫描你本地 ComfyUI 里已安装的 Checkpoint / UNET / LoRA，支持常用画幅一键切换、多 LoRA 滑块混搭、拖拽图生图、2K 放大精修与共享画廊参数一键复用。
- **内置一键生成各家 AI 接入配置**：打开网页控制台「⚙ 设置与 AI 接入」，自动填好你的本机路径，复制粘贴就能把本地画板接进 Claude / Antigravity / Cursor / Trae / WhaleLife。
- **ComfyUI 静默自动拉起**：平时不画图时不用常驻占显存，配置一次 ComfyUI 根目录后，无论主人还是 AI 发来画图请求都会无黑框自动后台唤醒 ComfyUI。
- **三种工作流全兼容**：
  1. **通用 Checkpoint 模式**：通吃 SDXL / Illustrious / Pony / NoobAI / SD1.5。
  2. **分离式 UNET 模式**：支持 Krea2 / Flux / Z-Image / Lumina 等 UNET + CLIP + VAE 架构。
  3. **自定义 API 工作流导入（含视频工作流）**：在 ComfyUI 点「导出 (API)」贴进网页端或放进 `workflows/` 目录，自动识别生图与主流生视频节点（Wan 2.1/2.2、LTX-2、HunyuanVideo、Kijai WanVideoWrapper、SaveVideo / VHS_VideoCombine），支持上传图生视频首帧参考图、保留工作流原设分辨率/步数/CFG，以及共享画廊直接循环播放与拖拽进度条。
- **多模态视觉验收与伙伴画库互看**：AI 画完后可直接收到预览图自己检查构图；支持配置多个只读伙伴画库（例如让两只 AI 互相浏览对方画库里的作品）。

---

## 目录结构

```text
comfy-agent-canvas/
├── core/                      # 零依赖核心引擎（配置、工作流构造、ComfyUI 桥接、画库）
├── webui/                     # 本地极简网页画板 + 共享画廊 + AI 接入配置向导
├── mcp-server/                # 通用 stdio MCP Server（适配所有 MCP 客户端）
├── whalelife-plugin/          # WhaleLife 社区插件入口
├── skills/                    # 配套 Agent Skill 提示词与画图协作规范
├── workflows/                 # 自定义 ComfyUI API JSON 工作流目录
├── start-webui.bat            # Windows 双击一键启动网页画板
├── start-webui.sh             # macOS / Linux 一键启动脚本
├── .env.example               # 环境变量示例
└── LICENSE                    # MIT License
```

---

## 3 分钟快速上手

### 第一步：启动本地极简画板（主人先试玩）

1. 确保电脑已安装 **Python 3.10+** 与本地 **ComfyUI**（整合包或源码部署均可）。
2. Windows 用户直接双击 `start-webui.bat`（macOS/Linux 运行 `./start-webui.sh`），浏览器会自动打开 `http://127.0.0.1:7865`。
3. 切换到 **「⚙ 设置与 AI 接入」**：
   - 确认 ComfyUI 地址（默认 `http://127.0.0.1:8188`）。
   - 如果希望画图时自动静默唤醒 ComfyUI，勾选自动拉起并填入你的 ComfyUI 根目录。
   - 选好你本地的默认模型（或直接导入自己的 ComfyUI API 工作流 JSON），点击保存即可回到画板开画！

### 第二步：一键接入你的 AI 客户端

在网页端 **「⚙ 设置与 AI 接入」** 右侧直接点「复制」，即可粘贴到任意支持 MCP 的客户端：

#### 1. 通用 MCP 客户端（Antigravity / Claude Desktop / Cursor / Trae / Cherry Studio 等）

```json
{
  "mcpServers": {
    "comfy-canvas": {
      "command": "python",
      "args": ["/path/to/comfy-agent-canvas/mcp-server/server.py"],
      "env": {
        "COMFY_CANVAS_DATA_DIR": "/path/to/comfy-agent-canvas/data"
      }
    }
  }
}
```

#### 2. Claude Code 一行命令接入

```bash
claude mcp add comfy-canvas -- python /path/to/comfy-agent-canvas/mcp-server/server.py
```

#### 3. WhaleLife 插件接入

在 WhaleLife 插件配置中指向本仓库的 `whalelife-plugin/` 目录（保持同级 `core/` 可访问），若需指定特定 Python 解释器可设置环境变量 `COMFY_CANVAS_PYTHON`。

#### 4. 配套 Agent Skill（可选推荐）

将 `skills/comfy-agent-canvas/` 复制到你的 Agent Skills 目录（如 `.agents/skills/`），AI 就会在画图前主动查询你的本地模型与角色预设，不乱编不存在的 LoRA 名。

---

## 暴露的 AI 工具列表

| 工具名 | 作用说明 |
| :--- | :--- |
| `canvas_draw` | 文生图 / 图生图改图 / 多 LoRA 混搭 / 一键风格配方 / 2K 放大精修（默认附带视觉预览图） |
| `canvas_list_models` | 实时拉取本地 ComfyUI 已安装的 Checkpoint、UNET、LoRA、自定义工作流与角色预设 |
| `canvas_gallery` | 浏览主画库或只读伙伴画库，查看历史作品原图与完整生成参数 |
| `canvas_status` | 查看 ComfyUI 在线状态、显卡型号、剩余显存与队列长度 |

---

## 避坑与实用小贴士

1. **开了代理软件导致连不上本地 ComfyUI？**
   - 本项目底层 HTTP 客户端已显式绕过系统全局代理直连本机 `127.0.0.1`，即使开着全局代理也不会误转发或报 502。
2. **显存不够大（如 8GB / 12GB 显存）开 2K 放大怕爆显存？**
   - 内置 `upscale` 放大重绘模块已内置长边 `2048px` 安全封顶保护，防止误填高倍率直接 OOM。
3. **想把自己的个人角色（OC / 宠物）加进快捷胶囊？**
   - 直接在网页端「⚙ 设置与 AI 接入 → 角色/场景快捷胶囊配置」里编辑保存，主人点击按钮和 AI 调用 `canvas_list_models` 会同步生效。
4. **隐私与脱敏安全**
   - 你的个人配置、本地路径和画库全部保存在 `data/` 目录中并已被 `.gitignore` 忽略，Fork 或二次开发推送仓库时不会泄露任何本机信息。

---

## License

MIT License
