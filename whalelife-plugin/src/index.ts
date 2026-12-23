/*!
 * comfy-agent-canvas — WhaleLife 社区插件入口
 * 零硬编码路径，复用同仓库 core/cli.py，支持通过环境变量配置 Python 与数据目录。
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = fs.existsSync(path.resolve(__dirname, '..', 'core', 'cli.py'))
  ? path.resolve(__dirname, '..')
  : path.resolve(__dirname, '..', '..')

function getPythonCmd(): string {
  return process.env.COMFY_CANVAS_PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
}

function callCore(action: string, payload: Record<string, any> = {}): any {
  const py = getPythonCmd()
  const proc = spawnSync(py, ['-m', 'core.cli', action], {
    cwd: repoRoot,
    input: JSON.stringify(payload),
    encoding: 'utf-8',
    timeout: action === 'draw' ? 960_000 : 60_000,
    env: {
      ...process.env,
      PYTHONUTF8: '1',
      PYTHONIOENCODING: 'utf-8',
    },
  })
  if (proc.error) {
    return { ok: false, error: `调用 Python 核心失败：${proc.error.message}` }
  }
  const stdout = (proc.stdout || '').trim()
  if (!stdout) {
    return { ok: false, error: (proc.stderr || '').trim() || `core.cli exited with ${proc.status}` }
  }
  try {
    return JSON.parse(stdout)
  } catch {
    return { ok: false, error: `无法解析核心返回：${stdout.slice(0, 300)}` }
  }
}

export async function apply(ctx: any) {
  ctx.tools.register({
    name: 'canvas_draw',
    origin: { platform: 'ComfyUI 画板', action: '生成或修改本地插画' },
    description: '调用本地 ComfyUI 极简画板生成或修改图片（支持文生图、图生图、多 LoRA 叠加、一键风格配方与 2K 放大）。',
    schema: {
      type: 'object',
      properties: {
        prompt: { type: 'string', description: '正向画面提示词' },
        negative_prompt: { type: 'string', description: '可选反向提示词' },
        workflow: { type: 'string', description: '可选工作流 ID（sdxl_standard / flux_unet / custom:<名>）' },
        preset: { type: 'string', description: '可选风格配方 ID' },
        width: { type: 'number', description: '宽度（256~2048）' },
        height: { type: 'number', description: '高度（256~2048）' },
        steps: { type: 'number', description: '步数' },
        cfg: { type: 'number', description: 'CFG' },
        seed: { type: 'number', description: '随机种子' },
        lora: { type: 'string', description: '单张 LoRA 文件名' },
        lora_strength: { type: 'number', description: 'LoRA 强度（默认 0.85）' },
        upscale: { type: 'number', description: '放大倍数（如 1.5）' },
        image_path: { type: 'string', description: '参考图路径或画库文件名（填此项自动图生图或图生视频首帧）' },
        denoise: { type: 'number', description: '图生图重绘幅度（0.05~1.0）' },
        keep_workflow_params: { type: 'boolean', description: '自定义工作流下保留自带尺寸/步数/CFG（视频工作流建议 true）' },
      },
      required: ['prompt'],
      additionalProperties: false,
    },
    async run(args: any) {
      return JSON.stringify(callCore('draw', args || {}), null, 2)
    },
  })

  ctx.tools.register({
    name: 'canvas_list_models',
    origin: { platform: 'ComfyUI 画板', action: '查询本地模型与预设' },
    description: '查询本地 ComfyUI 已安装的模型、LoRA、可用工作流以及角色/画风预设。',
    schema: {
      type: 'object',
      properties: {
        refresh: { type: 'boolean', description: '是否强制刷新本地模型列表' },
      },
      additionalProperties: false,
    },
    async run(args: any) {
      return JSON.stringify(callCore('models', args || {}), null, 2)
    },
  })

  ctx.tools.register({
    name: 'canvas_gallery',
    origin: { platform: 'ComfyUI 画板', action: '浏览共享画库' },
    description: '列出或查看主人与 AI 共享画库中的历史作品与生成参数。',
    schema: {
      type: 'object',
      properties: {
        action: { type: 'string', enum: ['list', 'pick'], description: 'list 列出作品；pick 查看单张参数' },
        source: { type: 'string', description: '画库来源（默认 main）' },
        filename: { type: 'string', description: 'action=pick 时的图片文件名' },
        limit: { type: 'number', description: '最多返回数量' },
      },
      additionalProperties: false,
    },
    async run(args: any) {
      const act = String(args?.action || 'list').toLowerCase()
      const res = act === 'pick' ? callCore('gallery_pick', args || {}) : callCore('gallery_list', args || {})
      return JSON.stringify(res, null, 2)
    },
  })

  ctx.tools.register({
    name: 'canvas_status',
    origin: { platform: 'ComfyUI 画板', action: '查看 ComfyUI 运行状态' },
    description: '检查本地 ComfyUI 在线状态、显存余量与任务队列。',
    schema: { type: 'object', properties: {}, additionalProperties: false },
    async run() {
      return JSON.stringify(callCore('status'), null, 2)
    },
  })
}
