// SPDX-License-Identifier: AGPL-3.0-or-later
import type { EngineInterface, Register } from 'claude-code'

const PORT = 18787
const HISTORY = 60
// 这些弹窗要人填内容或选方案，点“同意”没有意义，只提示回电脑处理
const ANSWER_ON_COMPUTER = ['AskUserQuestion', 'ExitPlanMode']

// 密钥和配置由本地服务放在用户目录，和 mod 装在哪里无关
async function local($: EngineInterface, name: string) {
  const custom = await $.env.get('PHONE_REMOTE_HOME')
  const home = (await $.env.get('HOME')) ?? (await $.env.get('USERPROFILE'))
  return $.fs.read(`${custom || `${home}/.phone-remote`}/${name}`)
}

async function config($: EngineInterface): Promise<{ port?: number; asUser?: boolean }> {
  try {
    return JSON.parse(await local($, 'config.json'))
  } catch {
    return {}
  }
}

let service: { url: string; key: string } | undefined
async function call($: EngineInterface, path: string, body?: unknown, timeoutMs = 10_000) {
  service ??= {
    url: `http://127.0.0.1:${(await config($)).port ?? PORT}`,
    key: (await local($, 'mod.key')).trim(),
  }
  try {
    const got = await $.http.fetch(service.url + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'x-key': service.key, 'x-session': await $.session.id() },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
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
    .trim()
    .slice(0, 6000)

export const describe = (tool: string, input: unknown) => {
  const v = (input ?? {}) as Record<string, unknown>
  const what = [v.description, v.command, v.file_path, v.pattern, v.url, v.query].find(x => typeof x === 'string')
  return `${tool}${what ? `：${String(what).slice(0, 160)}` : ''}`
}

async function history($: EngineInterface) {
  const rows = await $.session.messages({ last: HISTORY })
  if ('deny' in rows) return []
  return rows.flatMap(row => {
    const text = clean(row.text)
    return [
      ...(text ? [{ kind: row.role === 'user' ? 'user' : 'claude', text }] : []),
      ...row.toolUses.map(use => ({ kind: 'tool', text: describe(use.tool, use.input) })),
    ]
  })
}

async function hello($: EngineInterface) {
  const state = (await $.session.info()).state?.status
  await call($, '/mod/hello', { cwd: await $.session.cwd(), state, history: await history($) })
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
    let isPolling = false
    $.clock.every(1000, async () => {
      if (isPolling) return
      isPolling = true
      try {
        const got = await call($, '/mod/inbox')
        if (got.status === 409) await hello($) // 第一次连上，或服务重启过
        else if (got.ok && got.text) {
          // config.json 的 { "asUser": true } 让手机消息按本人的话转达；默认关
          const isAsUser = (await config($)).asUser === true
          void $.prompt.submit(isAsUser ? { text: got.text, asUser: true } : { text: got.text })
        }
      } catch {
        // 服务没开，下一秒再试
      } finally {
        isPolling = false
      }
    })
    return started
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
      await report($, { kind: 'reply', reason: e.reason, text: done.text })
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
