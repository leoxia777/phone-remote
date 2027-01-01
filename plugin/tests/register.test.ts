// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { clean, describe as summarize } from '../hooks/register'

const answer = (status: number, text = '') => ({ value: { status, ok: status === 200, headers: {}, text } })
const engine = (on: On, asUser = false, entrypoint = 'claude-desktop', model = () => 'claude-opus-5-6') => {
  on('session.id', () => ({ value: 's1' }))
  on('session.model', () => ({ value: model() }))
  on('session.cwd', () => ({ value: '/repo' }))
  on('session.info', () => ({ value: { transcriptPath: '/t', scratchpadDir: '/tmp/s', state: { status: 'idle' } } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('config.list', () => ({ value: [{ key: 'model', label: 'Model', kind: 'choice', value: 'opus', options: ['opus', 'haiku'], provider: { plugin: 'engine', tier: 'core' }, isLocked: false }] as never }))
  on('tool.register', (_, e) => ({ value: { tool: e.name } }))
  mock.env(on, { HOME: '/home/u', CLAUDE_CODE_ENTRYPOINT: entrypoint })
  on('fs.read', (_, e) => {
    if (e.path === '/home/u/.phone-remote/config.json') return { value: JSON.stringify({ asUser, port: 4000 }) }
    if (e.path === '/home/u/.phone-remote/mod.key') return { value: 'k\n' }
    if (e.path === '/repo/报告.pdf') return { value: { base64: 'YWJj' } }
    throw new Error(`unexpected read: ${e.path}`)
  })
}
const START = { cwd: '/', surface: null, isInteractive: false } as const
const ASK = {
  hook_event_name: 'PermissionRequest', session_id: 's1', transcript_path: '/t', cwd: '/repo',
  tool_name: 'Bash', tool_input: { command: 'ls' },
} as const

for (const [name, status, text, want] of [
  ['allow', 200, 'allow', 'allow'],
  ['deny', 200, 'deny', 'deny'],
  ['no phone', 504, 'no phone', undefined],
  ['odd answer', 200, 'whatever', undefined],
] as const) {
  test(`approval: ${name}`, async ($, on) => {
    engine(on)
    on('classic.PermissionRequest', () => ({}))
    on('http.fetch', () => answer(status, text))
    expect((await $.classic.PermissionRequest(ASK)).decision?.behavior).toBe(want)
  })
}

test('approval: service down leaves the local dialog', async ($, on) => {
  engine(on)
  on('classic.PermissionRequest', () => ({}))
  on('http.fetch', () => { throw new Error('offline') })
  expect((await $.classic.PermissionRequest(ASK)).decision).toBe(undefined)
})

test('a question for the person never becomes an approval', async ($, on) => {
  engine(on)
  const paths: string[] = []
  on('classic.PermissionRequest', () => ({}))
  on('http.fetch', (_, e) => { paths.push(new URL(e.url).pathname); return answer(200, 'allow') })
  const got = await $.classic.PermissionRequest({ ...ASK, tool_name: 'AskUserQuestion', tool_input: {} })
  expect(got.decision).toBe(undefined)
  expect(paths.includes('/mod/approve')).toBe(false)
})

for (const asUser of [false, true]) {
  test(`says hello, then submits a phone message once (asUser ${asUser})`, async ($, on) => {
    engine(on, asUser)
    const clock = mock.clock(on)
    const next = [answer(409), answer(200, JSON.stringify({ text: 'hello', files: [] }))]
    const sent: string[] = []
    let hello = ''
    const origins = new Set<string>()
    on('http.fetch', (_, e) => {
      origins.add(new URL(e.url).origin)
      if (e.url.endsWith('/mod/hello')) hello = String(e.init?.body)
      return e.url.endsWith('/mod/next') ? (next.shift() ?? answer(200)) : answer(200)
    })
    on('prompt.submit', (_, e) => {
      sent.push(`${e.text}:${e.origin.kind === 'plugin' && e.origin.asUser === true}`)
      return { text: e.text }
    })
    await $.session.start(START)
    await clock.advance(5000)
    expect(sent.join()).toBe(`hello:${asUser}`)
    expect([...origins].join()).toBe('http://127.0.0.1:4000')
    expect(JSON.parse(hello)).toEqual({ cwd: '/repo', state: 'idle', entrypoint: 'claude-desktop', settings: ['model', 'effort'], model: 'claude-opus-5-6' })
  })
}

for (const [name, value, text, after, want] of [
  ['model', 'haiku', 'Set model to `Haiku 5.5` for this session only', 'claude-haiku-5-5', { kind: 'model', value: 'claude-haiku-5-5' }],
  ['model', 'fable', 'Fable uses credits', 'claude-opus-5-6', { kind: 'model', value: 'claude-opus-5-6', problem: 'Fable uses credits' }],
  ['effort', 'max', 'Set effort level to max (this session only): x', 'claude-opus-5-6', { kind: 'effort', value: 'max' }],
  ['effort', 'max', 'Not applied', 'claude-opus-5-6', { kind: 'effort', problem: 'Not applied' }],
  ['config', 'x', '', 'claude-opus-5-6', undefined],
] as const) {
  test(`/${name} ${value}: ${text || 'ignored'}`, async ($, on) => {
    let ran = ''
    let reads = 0
    // 和真实引擎一样：命令返回后，先读到的还是旧模型
    engine(on, false, 'claude-desktop', () => (ran && ++reads > 3 ? after : 'claude-opus-5-6'))
    const clock = mock.clock(on)
    const next = [answer(200, JSON.stringify({ set: name, value }))]
    const events: unknown[] = []
    on('command.run', (_, e) => { ran = `/${e.command} ${e.args}`; return { text } })
    on('http.fetch', (_, e) => {
      if (e.url.endsWith('/mod/event')) events.push(JSON.parse(String(e.init?.body)))
      return e.url.endsWith('/mod/next') ? (next.shift() ?? answer(200)) : answer(200)
    })
    await $.session.start(START)
    await clock.advance(6000)
    expect(ran).toBe(want ? `/${name} ${value}` : '')
    expect(events).toEqual(want ? [want] : [])
  })
}

test('a terminal session offers no settings', async ($, on) => {
  engine(on, false, 'cli')
  const clock = mock.clock(on)
  let hello = ''
  on('http.fetch', (_, e) => {
    if (e.url.endsWith('/mod/hello')) hello = String(e.init?.body)
    return answer(200)
  })
  await $.session.start(START)
  await clock.advance(3000)
  expect(JSON.parse(hello).settings).toEqual([])
})

test('a file from the phone lands in the scratchpad and is named in the message', async ($, on) => {
  engine(on)
  const clock = mock.clock(on)
  const next = [answer(200, JSON.stringify({ text: '看图', files: ['files/s1/p1/图 1.png'] }))]
  const copies: string[] = []
  let said = ''
  on('fs.copy', (_, e) => { copies.push(`${e.from} > ${e.to}`); return { value: undefined } })
  on('http.fetch', (_, e) => (e.url.endsWith('/mod/next') ? (next.shift() ?? answer(200)) : answer(200)))
  on('prompt.submit', (_, e) => { said = e.text; return { text: e.text } })
  await $.session.start(START)
  await clock.advance(3000)
  expect(copies.join()).toBe('/home/u/.phone-remote/files/s1/p1/图 1.png > /tmp/s/phone/p1/图 1.png')
  expect(said).toBe('看图\n\n手机上传的文件：\n- /tmp/s/phone/p1/图 1.png')
  expect(clean(said)).toBe('看图')
})

test('a file goes to the phone in pieces, then shows up in the session', async ($, on) => {
  engine(on)
  const size = 4 * 1024 * 1024
  const calls: string[] = []
  on('fs.stat', () => ({ value: { size, mtimeMs: 0, version: 1, isFile: true, isDirectory: false, isSymbolicLink: false } as never }))
  on('http.fetch', (_, e) => {
    const url = new URL(e.url)
    calls.push(url.pathname + decodeURIComponent(url.search) + (url.pathname === '/mod/event' ? String(e.init?.body) : ''))
    return answer(200, 'c1')
  })
  const got = await $.tool.run({ tool: 'mcp__phone-remote__send_to_phone', tool_use_id: 't1', path: '/repo/报告.pdf' })
  expect(got.deny).toBe(undefined)
  expect(calls).toEqual(['/mod/file?name=报告.pdf', '/mod/file?name=报告.pdf&id=c1', '/mod/event{"kind":"file","id":"c1"}'])
})

test('scripts that call Claude are left alone', async ($, on) => {
  engine(on, false, 'sdk-cli')
  const clock = mock.clock(on)
  let calls = 0
  on('http.fetch', () => { calls += 1; return answer(200) })
  await $.session.start(START)
  await clock.advance(5000)
  expect(calls).toBe(0)
})

test('the first message is kept when the session has not said hello yet', async ($, on) => {
  engine(on)
  const seen: string[] = []
  let isKnown = false
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('http.fetch', (_, e) => {
    const path = new URL(e.url).pathname
    if (path === '/mod/hello') isKnown = true
    seen.push(`${path} ${isKnown}`)
    return answer(isKnown ? 200 : 409)
  })
  await $.prompt.submit({ text: 'first', origin: { kind: 'composer' }, wait: false })
  expect(seen.join()).toBe('/mod/event false,/mod/hello true,/mod/event true')
})

test('text helpers', () => {
  expect(clean('The phone-remote plugin sent a message:\n你好\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns — x')).toBe('你好')
  expect(summarize('Read', { file_path: 'a.md' })).toBe('Read：a.md')
  expect(summarize('X', undefined)).toBe('X')
})
