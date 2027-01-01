// SPDX-License-Identifier: AGPL-3.0-or-later
import type { EngineInterface, Register } from 'claude-code'

const PORT = 18787
const CHUNK = 3 * 1024 * 1024 // 引擎一次最多读 4 MB
const SEND_FILE = 'mcp__phone-remote__send_to_phone'
// 这些弹窗要人填内容或选方案，点“同意”没有意义，只提示回电脑处理
const ANSWER_ON_COMPUTER = ['AskUserQuestion', 'ExitPlanMode']

// 密钥、配置和收发的文件由本地服务放在用户目录，和 mod 装在哪里无关
async function place($: EngineInterface, name: string) {
  const custom = await $.env.get('PHONE_REMOTE_HOME')
  // Windows 上先看 USERPROFILE，和本地服务取的是同一个文件夹
  const home = (await $.env.get('USERPROFILE')) ?? (await $.env.get('HOME'))
  return `${custom || `${home}/.phone-remote`}/${name}`
}
const local = async ($: EngineInterface, name: string) => $.fs.read(await place($, name))

// sdk-* 是脚本调用的 claude -p 之类，不是人开的会话，不打扰手机
const entrypoint = async ($: EngineInterface) => (await $.env.get('CLAUDE_CODE_ENTRYPOINT')) ?? 'cli'
const isScript = async ($: EngineInterface) => (await entrypoint($)).startsWith('sdk')

async function config($: EngineInterface): Promise<{ port?: number; asUser?: boolean }> {
  try {
    return JSON.parse(await local($, 'config.json'))
  } catch {
    return {}
  }
}

const isBytes = (body: unknown): body is { base64: string } =>
  typeof body === 'object' && body !== null && typeof (body as { base64?: unknown }).base64 === 'string'

let service: { url: string; key: string } | undefined
async function call($: EngineInterface, path: string, body?: unknown, timeoutMs = 10_000) {
  if (await isScript($)) throw new Error('not a session a person opened')
  service ??= {
    url: `http://127.0.0.1:${(await config($)).port ?? PORT}`,
    key: (await local($, 'mod.key')).trim(),
  }
  try {
    const got = await $.http.fetch(service.url + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'x-key': service.key, 'x-session': await $.session.id() },
      ...(body === undefined ? {} : { body: isBytes(body) ? body : JSON.stringify(body) }),
      timeoutMs,
    })
    if (got.status === 403) service = undefined // 密钥换过，下次重读
    return got
  } catch (error) {
    service = undefined // 服务没开或换了端口，下次重读
    throw error
  }
}
const report = ($: EngineInterface, body: unknown) => call($, '/mod/event', body, 2000).catch(() => undefined)

// 去掉引擎加在消息外面的说明文字，手机上只显示正文
export const clean = (text: string) =>
  text
    .replace(/<system-reminder>[\s\S]*?<\/system-reminder>/g, '')
    .replace(/^\s*The [\w-]+ plugin sent a message:\n/, '')
    .replace(/\n+This is how Claude Code surfaces a prompt a plugin submits[\s\S]*$/, '')
    .replace(/\n+手机上传的文件：\n(- .*\n?)+$/, '')
    .trim()
    .slice(0, 6000)

export const describe = (tool: string, input: unknown) => {
  const v = (input ?? {}) as Record<string, unknown>
  const what = [v.description, v.command, v.file_path, v.pattern, v.url, v.query].find(x => typeof x === 'string')
  return `${tool}${what ? `：${String(what).slice(0, 160)}` : ''}`
}

// 手机上能换哪些设置。只给桌面 App：终端里的 /model 和 /effort 会连默认值一起改掉
async function settings($: EngineInterface) {
  if ((await entrypoint($)) !== 'claude-desktop') return []
  const row = await $.config.list().then(rows => rows.find(r => r.key === 'model'), () => undefined)
  return row && !row.isLocked ? ['model', 'effort'] : []
}

// 会话正忙时，引擎会等这一轮结束再换
let effort: string | undefined
async function change($: EngineInterface, name: string, value: string) {
  if (name !== 'model' && name !== 'effort') return
  const before = await $.session.model()
  const text = await $.command.run({ command: name, args: value }).then(got => got.text ?? '', String)
  let now: string | undefined
  if (name === 'effort') {
    now = text.match(/^Set effort level to (\w+)/)?.[1]
    effort = now ?? effort
  } else {
    // 命令返回后，要过一会儿才读得到新模型
    for (let n = 0; n < 10 && (now ?? before) === before; n++) {
      if (n) await $.clock.sleep(200)
      now = await $.session.model()
    }
  }
  const isDone = name === 'effort' ? now !== undefined : now !== before || text.startsWith('Set model to')
  await report($, { kind: name, value: now, ...(isDone ? {} : { problem: text.slice(0, 300) || '没有说明原因' }) })
}

async function hello($: EngineInterface) {
  const state = (await $.session.info()).state?.status
  // 历史由本地服务从会话记录里读，这里只报到
  await call($, '/mod/hello', { cwd: await $.session.cwd(), state, entrypoint: await entrypoint($), settings: await settings($), model: await $.session.model(), effort })
}

// 手机传来的文件放进会话的临时文件夹，Claude 读那里不用再问人
async function received($: EngineInterface, files: string[]) {
  const scratch = (await $.session.info()).scratchpadDir
  const paths: string[] = []
  for (const file of files) {
    const from = await place($, file)
    const [id, name] = file.split('/').slice(-2)
    const to = `${scratch}/phone/${id}/${name}`
    paths.push(scratch ? await $.fs.copy(from, to).then(() => to, () => from) : from)
  }
  return paths
}

async function submit($: EngineInterface, message: { text: string; files: string[] }) {
  const paths = await received($, message.files)
  const text = paths.length
    ? `${message.text || '我从手机传了文件给你。'}\n\n手机上传的文件：\n${paths.map(p => `- ${p}`).join('\n')}`
    : message.text
  // config.json 的 { "asUser": true } 让手机消息按本人的话转达；默认关
  const isAsUser = (await config($)).asUser === true
  await $.prompt.submit(isAsUser ? { text, asUser: true } : { text })
}

async function sendToPhone($: EngineInterface, path: string) {
  const { size } = await $.fs.stat(path)
  const name = encodeURIComponent(path.split(/[\\/]/).pop() ?? 'file')
  let id = ''
  let sent = 0
  do {
    const part = await $.fs.read(path, { as: 'bytes', offset: sent, length: CHUNK })
    const got = await call($, `/mod/file?name=${name}${id && `&id=${id}`}`, part, 60_000)
    if (!got.ok) throw new Error(got.status === 413 ? '文件超过 200 MB' : `本地服务返回 ${got.status}`)
    id = got.text
    sent += CHUNK
  } while (sent < size)
  const got = await call($, '/mod/event', { kind: 'file', id })
  if (!got.ok) throw new Error(`本地服务返回 ${got.status}`)
}

// 流式文字攒批后按顺序发，避免乱序
let pending = ''
let sending: Promise<void> | undefined
function stream($: EngineInterface, text: string) {
  pending += text
  sending ??= (async () => {
    while (pending) {
      const batch = pending
      pending = ''
      await report($, { kind: 'delta', text: batch })
    }
    sending = undefined
  })()
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    if (await isScript($)) return started
    await $.tool.register({
      name: 'send_to_phone',
      description:
        "Sends one file from this computer to the user's phone page, where they can preview or download it. " +
        'Use it when the user asks to get, see or receive a file on their phone (for example "发到我手机"). ' +
        'Pass an absolute path to a finished file, at most 200 MB.',
      inputSchema: {
        type: 'object',
        properties: { path: { type: 'string', description: 'Absolute path of the file' } },
        required: ['path'],
      },
      isDeferred: false,
      title: '发到手机',
    })
    let isPolling = false
    let isKnown = false // mod 刚加载或刚更新，先报到一次
    $.clock.every(1000, async () => {
      if (isPolling) return
      isPolling = true
      try {
        if (!isKnown) {
          await hello($)
          isKnown = true
        }
        const got = await call($, '/mod/next')
        if (got.status === 409) await hello($) // 服务重启过
        else if (got.ok && got.text) {
          const message = JSON.parse(got.text)
          void (message.set ? change($, message.set, message.value) : submit($, message))
        }
      } catch {
        // 服务没开，下一秒再试
      } finally {
        isPolling = false
      }
    })
    return started
  })

  on('tool.run', { tool: SEND_FILE }, async ($, e) => {
    const { path } = e as { path?: unknown } // 工具的参数直接在 e 上
    if (typeof path !== 'string') return { deny: '缺少文件路径' }
    try {
      await sendToPhone($, path)
      return { result: '已发到手机页面' }
    } catch (error) {
      return { deny: `没有发到手机：${error instanceof Error ? error.message : String(error)}` }
    }
  })

  on('session.end', async ($, e, next) => {
    await call($, '/mod/event', { kind: 'bye' }, 500).catch(() => undefined)
    return next(e)
  })

  on('session.state', async ($, e, next) => {
    await report($, { kind: 'state', status: e.status })
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    // 手机发的由服务端记过了，这里只补电脑等其他来源的
    const isFromPhone = e.origin.kind === 'plugin' && e.origin.name === $.plugin.name
    const text = clean(e.text)
    if (!isFromPhone && text) {
      const said = { kind: 'user', from: e.origin.kind, text }
      const got = await report($, said)
      if (got?.status === 409) {
        // 会话刚启动还没登记过：先登记再补报，不然这句会丢
        await hello($).catch(() => undefined)
        await report($, said)
      }
    }
    return next(e)
  }).catch(($, e, next) => next(e))

  on('turn.step', async function* ($, e, next) {
    const isMain = e.agentId === undefined
    if (isMain && e.effort !== undefined) effort = String(e.effort)
    const chunks = next(e)
    for await (const chunk of chunks) {
      if (isMain && chunk.kind === 'text') stream($, chunk.text)
      yield chunk
    }
    const step = await chunks.result
    if (isMain) {
      await sending
      for (const use of step.toolUses) await report($, { kind: 'tool', text: describe(use.name, use.input) })
    }
    return step
  })

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    if (e.agentId === undefined) {
      await sending
      await report($, { kind: 'reply', reason: e.reason, text: done.text, model: await $.session.model(), effort })
    }
    return done
  })

  on('session.measure', async ($, e, next) => {
    if (e.rateLimits.length) await report($, { kind: 'usage', rateLimits: e.rateLimits })
    return next(e)
  })

  // 只在真的要弹窗问人时触发。只有人在手机上点了才算数，
  // 没人答、断线、出错，都交回电脑上的确认弹窗
  on('classic.PermissionRequest', async ($, e, next) => {
    if (ANSWER_ON_COMPUTER.includes(e.tool_name)) {
      await report($, { kind: 'note', text: 'Claude 在等你回答问题或确认计划，需要回电脑处理' })
      return next(e)
    }
    const got = await call($, '/mod/approve', { tool: e.tool_name, input: e.tool_input }, 260_000)
    if (got.ok && got.text === 'allow') return { decision: { behavior: 'allow' } }
    if (got.ok && got.text === 'deny') {
      return { decision: { behavior: 'deny', message: '用户在手机上拒绝了这个操作' } }
    }
    return next(e)
  }).catch(($, e, next) => next(e))
}
