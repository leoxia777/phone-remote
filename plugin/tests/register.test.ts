// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { clean, describe as summarize } from '../hooks/register'

const answer = (status: number, text = '') => ({ value: { status, ok: status === 200, headers: {}, text } })
const engine = (on: On, asUser = false) => {
  on('session.id', () => ({ value: 's1' }))
  on('session.cwd', () => ({ value: '/repo' }))
  on('session.info', () => ({ value: { transcriptPath: '/t', state: { status: 'idle' } } }))
  on('session.messages', () => ({ value: [
    { role: 'user', text: 'hi <system-reminder>x</system-reminder>', toolUses: [] },
    { role: 'assistant', text: 'yo', toolUses: [{ tool_use_id: 't', tool: 'Bash', input: { command: 'ls' } }] },
  ] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  mock.env(on, { HOME: '/home/u' })
  on('fs.read', (_, e) => {
    if (e.path === '/home/u/.phone-remote/config.json') return { value: JSON.stringify({ asUser, port: 4000 }) }
    if (e.path === '/home/u/.phone-remote/mod.key') return { value: 'k\n' }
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
  test(`says hello with history, then submits a phone message once (asUser ${asUser})`, async ($, on) => {
    engine(on, asUser)
    const clock = mock.clock(on)
    const inbox = [answer(409), answer(200, 'hello')]
    const sent: string[] = []
    let hello = ''
    const origins = new Set<string>()
    on('http.fetch', (_, e) => {
      origins.add(new URL(e.url).origin)
      if (e.url.endsWith('/mod/hello')) hello = String(e.init?.body)
      return e.url.endsWith('/mod/inbox') ? (inbox.shift() ?? answer(200)) : answer(200)
    })
    on('prompt.submit', (_, e) => {
      sent.push(`${e.text}:${e.origin.kind === 'plugin' && e.origin.asUser === true}`)
      return { text: e.text }
    })
    await $.session.start(START)
    await clock.advance(5000)
    expect(sent.join()).toBe(`hello:${asUser}`)
    expect([...origins].join()).toBe('http://127.0.0.1:4000')
    expect(JSON.parse(hello)).toEqual({ cwd: '/repo', state: 'idle', history: [
      { kind: 'user', text: 'hi' }, { kind: 'claude', text: 'yo' }, { kind: 'tool', text: 'Bash：ls' },
    ] })
  })
}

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
  await $.prompt.submit({ text: 'first', origin: { kind: 'composer' } })
  expect(seen.join()).toBe('/mod/event false,/mod/hello true,/mod/event true')
})

test('text helpers', () => {
  expect(clean('The phone-remote plugin sent a message:\n你好\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns — x')).toBe('你好')
  expect(summarize('Read', { file_path: 'a.md' })).toBe('Read：a.md')
  expect(summarize('X', undefined)).toBe('X')
})
