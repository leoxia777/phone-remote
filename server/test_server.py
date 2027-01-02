# SPDX-License-Identifier: AGPL-3.0-or-later
"""python3 server/test_server.py"""
import gzip, json, os, shutil, tempfile, threading, time, unittest, urllib.error, urllib.request
from unittest import mock

ROOT = tempfile.mkdtemp()
os.environ.update(PHONE_REMOTE_HOME=f'{ROOT}/home', CLAUDE_PROJECTS_DIR=f'{ROOT}/projects', CLAUDE_SESSIONS_DIR=f'{ROOT}/app')
import address, library, server  # noqa: E402

address.ask = lambda *args: None  # 不去问这台电脑上真的 Tailscale

httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
httpd.daemon_threads = True
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = f'http://127.0.0.1:{httpd.server_port}'


def req(path, body=None, key=None, sid=None, headers=None):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, headers=headers or {})
    r.add_header('X-Key', key or '')
    if sid:
        r.add_header('X-Session', sid)
    try:
        with urllib.request.urlopen(r, timeout=10) as got:
            return got.status, got.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def mod(sid, path, body=None):
    return req('/mod/' + path, body, server.MOD_KEY, sid)


def phone(path, body=None):
    return req(path, body, server.PHONE_KEY)


def feed(q=''):
    return json.loads(phone('/feed' + q)[1])


def session(sid):
    return next((s for s in feed()['sessions'] if s['id'] == sid), None)


def texts(sid):
    f = feed()
    first = next(s for s in f['sessions'] if s['id'] == sid)['first']
    return [i.get('text') or i.get('name') for i in f['items'] if i['sid'] == sid and i['id'] >= first]


def said(role, content, entry='cli', **more):
    kind = 'text' if isinstance(content, str) else None
    blocks = [{'type': 'text', 'text': content}] if kind else content
    return {'type': role, 'message': {'content': blocks}, 'entrypoint': entry, 'cwd': '/x/work',
            'timestamp': '2026-01-01T00:00:00.000Z', **more}


def write(path, *rows):
    path = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.writelines(json.dumps(r) + '\n' for r in rows)


def app_session(sid, **more):
    write(f'app/x/local_{sid}.json', {'sessionId': f'local_{sid}', 'cliSessionId': sid, 'title': f'标题 {sid}',
                                      'cwd': '/x/work', 'lastActivityAt': 5000, 'isArchived': False, **more})


class T(unittest.TestCase):
    def setUp(self):
        for name in ('app', 'projects', 'home/files'):
            shutil.rmtree(os.path.join(ROOT, name), ignore_errors=True)
        server.hub.__init__()
        self.woken = []
        server.CAN_WAKE = True
        server.wake = lambda row: server.can_wake(row) and not self.woken.append(row['local'])
        for sid in ('a', 'b'):
            mod(sid, 'hello', {'cwd': f'/x/{sid}', 'entrypoint': 'claude-desktop'})

    def ask(self, sid):
        out = {}
        t = threading.Thread(target=lambda: out.update(r=mod(sid, 'approve', {'tool': 'Bash', 'input': {'command': 'ls'}})))
        t.start()
        for _ in range(50):
            got = [i for i in feed()['items'] if i['kind'] == 'ask' and i['sid'] == sid and not i['answer']]
            if got:
                return t, out, got[0]['ask']
        self.fail('no ask')

    def test_keys(self):
        self.assertEqual(req('/feed')[0], 403)
        self.assertEqual(req('/feed', key=server.MOD_KEY)[0], 403)
        self.assertEqual(req('/mod/approve', {}, server.PHONE_KEY, 'a')[0], 403)
        self.assertEqual(mod('new', 'next')[0], 409)

    def test_messages_go_to_one_session(self):
        self.assertEqual(phone('/send', {'sid': 'a', 'text': 'hi'})[0], 200)
        self.assertEqual(mod('b', 'next')[1], '')
        self.assertEqual(json.loads(mod('a', 'next')[1]), {'text': 'hi', 'files': []})
        self.assertEqual(mod('a', 'next')[1], '')

    def test_stream_updates_one_item(self):
        f = feed()
        for t in ('你', '好'):
            mod('a', 'event', {'kind': 'delta', 'text': t})
        mod('a', 'event', {'kind': 'reply', 'reason': 'answer', 'text': '你好'})
        new = feed(f"?boot={f['boot']}&after={f['rev']}")['items']
        self.assertEqual([(i['sid'], i['text']) for i in new], [('a', '你好')])

    def test_two_asks_do_not_mix(self):
        feed()
        ta, oa, ia = self.ask('a')
        tb, ob, ib = self.ask('b')
        self.assertEqual(phone('/decide', {'sid': 'a', 'ask': ib, 'decision': 'allow'})[0], 409)
        phone('/decide', {'sid': 'a', 'ask': ia, 'decision': 'deny'})
        phone('/decide', {'sid': 'b', 'ask': ib, 'decision': 'allow'})
        ta.join(5), tb.join(5)
        self.assertEqual((oa['r'], ob['r']), ((200, 'deny'), (200, 'allow')))
        self.assertEqual(phone('/decide', {'sid': 'b', 'ask': ib, 'decision': 'deny'})[0], 409)

    def test_answered_on_computer(self):
        feed()
        t, out, _ = self.ask('a')
        mod('a', 'event', {'kind': 'state', 'status': 'busy'})
        t.join(5)
        self.assertEqual(out['r'][0], 504)

    def test_no_phone_or_away(self):
        self.assertEqual(mod('a', 'approve', {'tool': 'Bash'})[0], 504)
        feed()
        phone('/away', {})
        self.assertEqual(mod('a', 'approve', {'tool': 'Bash'})[0], 504)

    def test_every_session_is_listed_and_split_by_source(self):
        app_session('app1')
        app_session('gone', isArchived=True)
        write('projects/p/app1.jsonl', said('user', 'x', 'claude-desktop'))
        write('projects/p/deleted.jsonl', said('user', 'x', 'claude-desktop'))
        write('projects/p/term1.jsonl', said('user', '修一下登录\n第二行'), said('assistant', '好'))
        write('projects/p/term2.jsonl', said('user', 'x'), {'type': 'ai-title', 'aiTitle': '起好的名字'})
        write('projects/p/script.jsonl', said('user', 'x', 'sdk-cli'))
        self.assertTrue(server.hub.library.scan())
        self.assertFalse(server.hub.library.scan())
        got = {s['id']: (s['source'], s['title'], s['online'], s['can_send']) for s in feed()['sessions']}
        self.assertEqual(got, {
            'a': ('app', 'a', True, True), 'b': ('app', 'b', True, True),
            'app1': ('app', '标题 app1', False, True),
            'term1': ('cli', '修一下登录', False, False), 'term2': ('cli', '起好的名字', False, False)})

    def test_sidebar_levels(self):
        app_session('top', isStarred=True)
        app_session('kid', spawnedFrom={'sessionId': 'local_top'})
        app_session('grandkid', spawnedFrom={'sessionId': 'local_kid'}, originCwd='/x/other')
        app_session('filed', spawnedFrom={'sessionId': 'local_top'})
        app_session('side', spawnedFrom={'sessionId': 'local_top', 'btw': True})
        app_session('orphan', spawnedFrom={'sessionId': 'local_old'}, cwd='/x/work/.claude/worktrees/w1')
        app_session('old', isArchived=True)
        app_session('loop1', spawnedFrom={'sessionId': 'local_loop2'})
        app_session('loop2', spawnedFrom={'sessionId': 'local_loop1'})
        app_session('scratch', cwd='/y/Claude/scratch-workspaces/a/scratch-1')
        prefs = {'dframe-code-sections': {'acc': {'sections': [
                     {'id': 'g2', 'kind': 'manual', 'name': '乙', 'order': 3}, {'id': 'g1', 'kind': 'manual', 'name': '甲', 'order': 2},
                     {'id': 'pinned', 'kind': 'pinned', 'name': '', 'order': 0}]}},
                 'dframe-group-scopes': {'acc': {'groups': [{'id': 'g1', 'name': '甲'}], 'assignments': {'code:local_filed': 'g1', 'code:local_kid': 'gone'}}}}
        with open(library.APP_CONFIG, 'w') as f:
            json.dump({'mcpServers': {'x': {'env': {'TOKEN': 'secret-1'}}}, 'preferences': {'epitaxyPrefs': prefs}}, f)
        self.addCleanup(os.remove, library.APP_CONFIG)
        server.hub.library.scan()
        raw = phone('/feed')[1]
        self.assertNotIn('secret-1', raw)
        self.assertEqual(json.loads(raw)['groups'], [['g1', '甲'], ['g2', '乙']])
        got = {s['id']: (s['pinned'], s['group'], s['parent'], s['project']) for s in json.loads(raw)['sessions']}
        self.assertNotIn('side', got)
        self.assertEqual(got['top'], (True, '', '', '/x/work'))
        self.assertEqual(got['kid'], (False, '', 'top', '/x/work'))
        self.assertEqual(got['grandkid'], (False, '', 'top', '/x/other'))
        self.assertEqual(got['filed'], (False, 'g1', '', '/x/work'))
        self.assertEqual(got['orphan'], (False, '', '', '/x/work'))
        self.assertEqual(got['scratch'][3], '')
        self.assertIn('loop1', got)  # 互相指着也不会卡住

    def test_model_is_shown(self):
        app_session('app1', model='claude-opus-5-6', effort='high')
        reply = said('assistant', '好')
        reply['message']['model'] = 'claude-haiku-5-5-20260101'
        error = said('assistant', '出错了')
        error['message']['model'] = '<synthetic>'
        write('projects/p/term1.jsonl', said('user', '问'), reply, error)
        server.hub.library.scan()
        got = {s['id']: (s['model'], s['effort']) for s in feed()['sessions']}
        self.assertEqual((got['app1'], got['term1']), (('claude-opus-5-6', 'high'), ('claude-haiku-5-5-20260101', '')))

    KNOWN = [{'value': 'default', 'resolvedModel': 'claude-opus-5-6'},
             {'value': 'haiku', 'resolvedModel': 'claude-haiku-5-5', 'supportedEffortLevels': ['low', 'high']},
             {'value': 'fable', 'resolvedModel': 'claude-fable-5-2', 'supportedEffortLevels': ['low']},
             {'value': 'opus', 'resolvedModel': 'claude-opus-5-6', 'supportedEffortLevels': ['low', 'max']}]
    HELLO = {'cwd': '/x/work', 'entrypoint': 'claude-desktop', 'settings': ['model', 'effort'], 'model': 'claude-opus-5-5'}

    def app_with_models(self):
        app_session('a', model='claude-opus-5-5', effort='high')
        server.hub.library.scan()
        server.hub.models.learn = lambda *_: None
        server.hub.models.known = server.models.read(self.KNOWN)
        mod('a', 'hello', self.HELLO)

    def pick(self, name, value, sid='a'):
        return phone('/set', {'sid': sid, 'name': name, 'value': value})[0]

    def test_menu_is_like_the_app(self):
        self.app_with_models()
        menu = feed('?sid=a')['menu']
        self.assertEqual([(m['id'], m.get('more', False)) for m in menu], [
            ('claude-opus-5-6', False), ('claude-fable-5-2', False), ('claude-haiku-5-5', False), ('claude-opus-5-5', True)])
        self.assertNotIn('menu', feed('?sid=-'))
        server.hub.models.known = []  # 问不到 Claude Code 时，只列用过的
        self.assertEqual([(m['id'], m.get('more', False)) for m in feed('?sid=a')['menu']], [('claude-opus-5-5', False)])

    def test_switch_model_and_effort(self):
        self.app_with_models()
        for name, bad in (('model', 'opusplan'), ('model', 'x; rm'), ('model', None), ('model', ['haiku']),
                          ('effort', 'ultracode'), ('effort', None), ('config', 'x'), (None, None), (['model'], 'x')):
            self.assertEqual(self.pick(name, bad), 409, (name, bad))
        self.assertEqual(self.pick('model', 'claude-haiku-5-5', 'zzz'), 409)  # 没在运行
        self.assertEqual(self.pick('model', 'claude-haiku-5-5'), 200)
        self.assertEqual(self.pick('model', 'claude-opus-5-6'), 409)  # 一次换一个
        phone('/send', {'sid': 'a', 'text': '继续'})
        self.assertEqual(json.loads(mod('a', 'next')[1]), {'set': 'model', 'value': 'haiku'})
        self.assertEqual(json.loads(mod('a', 'next')[1])['text'], '继续')
        self.assertEqual((session('a')['switch'], session('a')['model']), ({'model': 'claude-haiku-5-5'}, 'claude-opus-5-5'))
        mod('a', 'event', {'kind': 'model', 'value': 'claude-haiku-5-5'})
        self.assertEqual((session('a')['switch'], session('a')['model']), ({}, 'claude-haiku-5-5'))
        self.assertEqual(self.pick('effort', 'max'), 409)  # 这个模型没有这一档
        self.assertEqual(self.pick('effort', 'low'), 200)
        self.assertEqual(json.loads(mod('a', 'next')[1]), {'set': 'effort', 'value': 'low'})
        mod('a', 'event', {'kind': 'effort', 'value': 'low'})
        self.assertEqual(session('a')['effort'], 'low')
        app_session('a', model='claude-opus-5-6', effort='high')  # 之后又在 App 里换了模型，强度没动
        server.hub.library.scan()
        self.assertEqual((session('a')['model'], session('a')['effort']), ('claude-opus-5-6', 'low'))
        mod('b', 'hello', {**self.HELLO, 'entrypoint': 'cli'})  # 终端里换会改掉默认值，不提供
        self.assertEqual(session('b')['can'], [])

    def test_model_that_needs_credits_is_marked(self):
        self.app_with_models()
        self.pick('model', 'claude-fable-5-2')
        mod('a', 'next')
        mod('a', 'event', {'kind': 'model', 'value': 'claude-opus-5-5', 'problem': 'Fable 5.2 uses usage credits and needs a one-time consent'})
        self.assertTrue(any(t.startswith('Fable 5.2 要用额外额度') for t in texts('a')))
        paid = lambda models: [m['id'] for m in models.menu([]) if m.get('paid')]
        server.hub.models.known = server.models.read(self.KNOWN)
        self.assertEqual(paid(server.hub.models), ['claude-fable-5-2'])
        again = server.models.Models(server.HOME)  # 重启后还记得
        again.known = server.hub.models.known
        self.assertEqual(paid(again), ['claude-fable-5-2'])
        self.pick('model', 'claude-fable-5-2')
        mod('a', 'event', {'kind': 'model', 'value': 'claude-fable-5-2'})  # 同意过了
        self.assertEqual(paid(server.hub.models), [])

    def test_choice_survives_a_restart(self):
        self.app_with_models()
        self.assertEqual(mod('a', 'next')[1], '')
        for name, value in (('model', 'claude-haiku-5-5'), ('effort', 'low')):
            self.pick(name, value)
            mod('a', 'next')
            mod('a', 'event', {'kind': name, 'value': value})
        mod('a', 'event', {'kind': 'bye'})
        self.assertEqual((session('a')['model'], session('a')['effort']), ('claude-haiku-5-5', 'low'))
        phone('/send', {'sid': 'a', 'text': '醒醒'})
        mod('a', 'hello', self.HELLO)  # App 按自己记的重新启动了它
        got = [json.loads(mod('a', 'next')[1]) for _ in range(3)]
        self.assertEqual(got[:2], [{'set': 'model', 'value': 'haiku'}, {'set': 'effort', 'value': 'low'}])
        self.assertEqual(got[2]['text'], '醒醒')
        mod('a', 'event', {'kind': 'effort', 'value': 'low'})
        mod('a', 'event', {'kind': 'model', 'value': 'claude-opus-5-5', 'problem': '用不了'})
        self.assertIn('模型没有换成：用不了', texts('a'))
        mod('a', 'hello', {**self.HELLO, 'effort': 'low'})  # 没换成就不再反复试
        self.assertEqual(mod('a', 'next')[1], '')
        mod('a', 'event', {'kind': 'reply', 'reason': 'answer', 'text': '', 'effort': 'high'})  # 在电脑上用命令换过
        self.assertEqual(session('a')['effort'], 'high')
        mod('a', 'hello', self.HELLO)
        self.assertEqual(mod('a', 'next')[1], '')

    def test_unknown_sidebar_format_keeps_the_list(self):
        app_session('app1')
        with open(library.APP_CONFIG, 'w') as f:
            json.dump({'preferences': {'epitaxyPrefs': {'dframe-code-sections': {'acc': {'sections': ['new']}}}}}, f)
        self.addCleanup(os.remove, library.APP_CONFIG)
        server.hub.library.scan()
        self.assertEqual((feed()['groups'], session('app1')['project']), ([], '/x/work'))

    def test_phone_gets_only_what_it_needs(self):
        for sid in ('a1', 'b1', 'c1'):
            app_session(sid)
        server.hub.library.scan()
        for sid in ('a1', 'b1'):
            mod(sid, 'hello', {'cwd': '/x/work', 'entrypoint': 'claude-desktop'})
            mod(sid, 'event', {'kind': 'user', 'text': f'问 {sid}'})
        ids = lambda f: sorted(s['id'] for s in f['sessions'])
        f = feed('?sid=-')
        self.assertEqual((ids(f), sorted(f['ids']), f['items']), (['a', 'a1', 'b', 'b1', 'c1'],) * 2 + ([],))
        at = f'?boot={f["boot"]}&after={f["rev"]}'
        mod('b1', 'event', {'kind': 'user', 'text': '又问'})
        g = feed(at + '&sid=-')
        self.assertEqual((ids(g), g['ids'], g['items']), (['b1'], None, []))
        # 打开 a1：内容全给，不等新消息，也不带别的会话的内容
        began = time.time()
        h = feed(f'?boot={g["boot"]}&after={g["rev"]}&sid=a1&since=0')
        self.assertLess(time.time() - began, 2)
        self.assertEqual(([i['text'] for i in h['items'] if i['kind'] == 'user'], h['sessions']), (['问 a1'], []))
        # 切走再切回，只补中间漏掉的
        mod('a1', 'event', {'kind': 'user', 'text': '漏掉的'})
        k = feed(f'?boot={h["boot"]}&after={feed()["rev"]}&sid=a1&since={h["rev"]}')
        self.assertEqual([i['text'] for i in k['items']], ['漏掉的'])
        # 归档的从列表消失；电脑服务重启后从头给
        app_session('c1', isArchived=True)
        server.hub.library.scan()
        self.assertEqual(sorted(feed(f'?boot={k["boot"]}&after={k["rev"]}&sid=-')['ids']), ['a', 'a1', 'b', 'b1'])
        self.assertEqual(ids(feed(f'?boot=old&after=999&sid=a1&since=999')), ['a', 'a1', 'b', 'b1'])
        self.assertEqual(len([i for i in feed()['items'] if i['kind'] == 'user']), 4)  # 更新前就开着的旧页面

    def test_pages_are_compressed(self):
        for path in ('/', '/feed?sid=-'):
            for n in range(30):
                app_session(f's{n}')
            server.hub.library.scan()
            r = urllib.request.Request(BASE + path, headers={'X-Key': server.PHONE_KEY, 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(r, timeout=10) as got:
                body = got.read()
                self.assertEqual(got.headers['Content-Encoding'], 'gzip')
            self.assertEqual(gzip.decompress(body).decode()[:1], '<' if path == '/' else '{')

    def test_history_comes_from_the_computer(self):
        app_session('app1')
        write('projects/p/app1.jsonl',
              said('user', '<system-reminder>x</system-reminder>你好'), said('user', '内部', isMeta=True),
              said('user', '<task-notification>x</task-notification>'), said('assistant', '子任务', isSidechain=True),
              said('assistant', [{'type': 'text', 'text': '看一下'}, {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ls'}}]),
              said('user', [{'type': 'tool_result', 'content': 'x'}]),
              {'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': '顺便改标题'}})
        server.hub.library.scan()
        self.assertEqual(feed()['items'], [])
        self.assertEqual(phone('/open', {'sid': 'app1'})[0], 200)
        self.assertEqual(texts('app1'), ['你好', '看一下', 'Bash：ls', '顺便改标题'])
        self.assertEqual(phone('/open', {'sid': '../app1'})[0], 404)

    def test_message_wakes_an_app_session(self):
        app_session('app1')
        write('projects/p/app1.jsonl', said('user', '以前的'))
        server.hub.library.scan()
        fid = phone('/upload?sid=app1&name=x.txt', b'x')[1]
        self.assertEqual(phone('/send', {'sid': 'app1', 'text': '继续', 'files': [fid]})[0], 200)
        self.assertEqual(self.woken, ['local_app1'])
        self.assertEqual(texts('app1'), ['以前的', 'x.txt', '继续'])
        self.assertEqual(mod('app1', 'next')[0], 409)
        mod('app1', 'hello', {'cwd': '/x/work', 'entrypoint': 'claude-desktop'})
        self.assertEqual(texts('app1'), ['以前的', 'x.txt', '继续'])
        self.assertEqual(json.loads(mod('app1', 'next')[1])['text'], '继续')

    def test_undelivered_message_is_withdrawn(self):
        app_session('app1')
        server.hub.library.scan()
        server.WAKE_SECONDS = 0.1
        try:
            phone('/send', {'sid': 'app1', 'text': '继续'})
            time.sleep(0.4)
        finally:
            server.WAKE_SECONDS = 30
        self.assertIn('没有送达', texts('app1')[-1])
        mod('app1', 'hello', {'cwd': '/x/work'})
        self.assertEqual(mod('app1', 'next')[1], '')

    def test_terminal_session_that_is_closed_takes_no_message(self):
        write('projects/p/term1.jsonl', said('user', 'x'))
        server.hub.library.scan()
        self.assertEqual(phone('/send', {'sid': 'term1', 'text': 'hi'})[0], 409)
        self.assertEqual(self.woken, [])

    def test_file_from_phone(self):
        code, fid = phone('/upload?sid=a&name=..%2F..%2Fevil%0A.txt', b'hello')
        self.assertEqual(code, 200)
        self.assertEqual(texts('a'), [])  # 还没发出去
        self.assertEqual(phone('/send', {'sid': 'b', 'files': [fid]})[0], 409)
        self.assertEqual(phone('/send', {'sid': 'a', 'text': '看这个', 'files': [fid]})[0], 200)
        got = json.loads(mod('a', 'next')[1])
        path = os.path.realpath(os.path.join(server.HOME, got['files'][0]))
        self.assertTrue(path.startswith(os.path.realpath(server.FILES) + os.sep))
        with open(path) as f:
            self.assertEqual(f.read(), 'hello')
        self.assertEqual(texts('a'), ['_.._evil_.txt', '看这个'])
        self.assertEqual(phone('/send', {'sid': 'a', 'files': [fid]})[0], 409)
        self.assertEqual(req('/upload?sid=a&name=x', b'x')[0], 403)
        self.assertEqual(phone('/upload?sid=..&name=x', b'x')[0], 400)

    def test_file_from_claude(self):
        fid = mod('a', 'file?name=%E6%8A%A5%E5%91%8A.pdf', b'abc')[1]
        self.assertEqual(mod('a', f'file?name=x&id={fid}', b'def')[1], fid)
        mod('a', 'event', {'kind': 'file', 'id': fid})
        item = next(i for i in feed()['items'] if i['kind'] == 'file')
        self.assertEqual((item['name'], item['size'], item['source']), ('报告.pdf', 6, 'claude'))
        self.assertEqual(req(item['url']), (200, 'abcdef'))
        self.assertEqual(req(item['url'], headers={'Range': 'bytes=2-3'}), (206, 'cd'))
        self.assertEqual(req(item['url'], headers={'Range': 'bytes=-2'}), (206, 'ef'))
        self.assertEqual(req(item['url'], headers={'Range': 'bytes=9-'})[0], 416)
        self.assertEqual(req('/file/a/cAAAAAAAAAAAAAAAA/x')[0], 404)
        self.assertEqual(req('/file/../home/mod.key')[0], 404)
        mod('a', 'hello', {'cwd': '/x/a'})  # 重新登记后还在
        self.assertEqual(texts('a'), ['报告.pdf'])

    def test_web_page_from_claude_never_runs_here(self):
        fid = mod('a', 'file?name=x.html', b'<script>1</script>')[1]
        with urllib.request.urlopen(f'{BASE}/file/a/{fid}/x.html') as got:
            self.assertIn('attachment', got.headers['Content-Disposition'])
            self.assertEqual(got.headers['Content-Type'], 'application/octet-stream')

    def set_account(self, user, password, key='k' * 32, age=0):
        path = os.path.join(server.HOME, 'setup.key')
        if key:
            server.write_private('setup.key', key)
            os.utime(path, (time.time() - age,) * 2)
        return req('/setup', {'key': 'k' * 32, 'user': user, 'password': password})

    def forget_account(self):
        server.misses.by_ip.clear()
        for name in ('account.json', 'setup.key'):
            if os.path.exists(os.path.join(server.HOME, name)):
                os.remove(os.path.join(server.HOME, name))

    def test_account_signs_in_a_new_phone(self):
        self.addCleanup(self.forget_account)
        login = lambda user, password: req('/login', {'user': user, 'password': password})
        self.assertEqual(login('admin', '')[0], 409)
        old = server.PHONE_KEY
        self.assertEqual(self.set_account('admin', 'correct horse'), (200, old))  # 设置页拿到密钥，直接进管理页
        self.assertEqual(server.PHONE_KEY, old)                         # 第一次设置，连着的手机不受影响
        self.assertEqual(login(' Admin ', 'correct horse'), (200, old))
        self.assertEqual(login('admin', 'wrong')[0], 403)
        self.assertEqual(login('root', 'correct horse')[0], 403)
        with open(os.path.join(server.HOME, 'account.json')) as f:
            self.assertNotIn('correct', f.read())
        self.assertEqual(self.set_account('leo', 'another one')[0], 200)  # 重设：旧手机全部退出
        self.assertEqual(req('/sessions', key=old)[0], 403)
        self.assertEqual(login('leo', 'another one'), (200, server.PHONE_KEY))
        self.assertNotEqual(server.PHONE_KEY, old)
        self.assertEqual(req('/sessions', key=server.PHONE_KEY)[0], 200)

    def test_only_this_computer_can_set_the_password(self):
        self.addCleanup(self.forget_account)
        self.assertEqual(self.set_account('admin', 'long enough', key=None)[0], 403)
        self.assertEqual(self.set_account('admin', 'long enough', key='x' * 32)[0], 403)
        self.assertEqual(self.set_account('admin', 'long enough', age=server.SETUP_SECONDS + 1)[0], 403)
        self.assertEqual(self.set_account('admin', 'short')[0], 400)
        self.assertEqual(self.set_account('a b', 'long enough')[0], 400)
        self.assertEqual(self.set_account('admin', 'long enough')[0], 200)
        self.assertEqual(self.set_account('admin', 'long enough', key=None)[0], 403)  # 凭证只能用一次

    def test_forgot_opens_the_page_only_on_the_computer(self):
        self.addCleanup(self.forget_account)
        self.addCleanup(server.asked.clear)
        opened = []
        ask = lambda kind='application/json': req('/forgot', {}, headers={'Content-Type': kind})
        with mock.patch.object(server, 'HAS_DESKTOP', True), mock.patch.object(server.webbrowser, 'open', lambda url: not opened.append(url)):
            self.assertEqual(ask('text/plain')[0], 400)                   # 别的网站能发的请求
            self.assertEqual(ask(), (200, ''))                            # 手机拿不到凭证
            self.assertEqual(ask(), (429, '1'))
            with mock.patch.object(server, 'ASK_GAP', 0):
                self.assertEqual([ask()[0] for _ in range(3)], [200, 200, 429])
            self.assertEqual((len(opened), len(set(opened))), (3, 1))     # 正在填的那一页不会失效
            key = opened[0].partition('#')[2]
            self.assertEqual(req('/setup', {'key': key, 'user': 'admin', 'password': 'long enough'})[0], 200)
            self.assertEqual(ask()[0], 200)                               # 设好了就重新计数
            self.assertNotIn(key, opened[-1])
        server.asked.clear()
        with mock.patch.object(server, 'HAS_DESKTOP', False):
            self.assertEqual(ask()[0], 501)

    def test_manage_page(self):
        self.addCleanup(self.forget_account)
        self.set_account('admin', 'correct horse')
        for path, body in (('/about', None), ('/password', {'user': 'x', 'password': 'long enough'}), ('/kick', {})):
            self.assertEqual(req(path, body)[0], 403)
            self.assertEqual(req(path, body, server.MOD_KEY)[0], 403)
        about = json.loads(phone('/about')[1])
        self.assertEqual((about['user'], about['online'], about['total']), ('admin', 2, 2))
        self.assertRegex(about['version'], r'^\d+\.\d+')
        self.assertNotIn(server.PHONE_KEY, json.dumps(about))
        old = server.PHONE_KEY
        self.assertEqual(phone('/password', {'user': 'admin', 'password': 'short'})[0], 400)
        self.assertEqual(server.PHONE_KEY, old)
        code, new = phone('/password', {'user': 'leo', 'password': 'another one'})
        self.assertEqual((code, new != old, req('/about', key=old)[0], req('/about', key=new)[0]), (200, True, 403, 200))
        self.assertEqual(req('/login', {'user': 'leo', 'password': 'another one'}), (200, new))
        code, last = phone('/kick', {})
        self.assertEqual((code, req('/about', key=new)[0], req('/about', key=last)[0]), (200, 403, 200))
        self.assertEqual(req('/login', {'user': 'leo', 'password': 'another one'}), (200, last))  # 密码没变

    def test_wrong_passwords_pause_sign_in(self):
        self.addCleanup(self.forget_account)
        self.set_account('admin', 'correct horse')
        for _ in range(server.TRIES):
            self.assertEqual(req('/login', {'user': 'admin', 'password': 'no'})[0], 403)
        self.assertEqual(req('/login', {'user': 'admin', 'password': 'correct horse'}), (429, '5'))
        with mock.patch.object(server, 'PAUSE', 0):
            self.assertEqual(req('/login', {'user': 'admin', 'password': 'correct horse'})[0], 200)

    def test_restart_replaces_history(self):
        write('projects/p/a.jsonl', said('user', 'again'))
        mod('a', 'event', {'kind': 'delta', 'text': '旧'})
        mod('a', 'hello', {'cwd': '/x/a'})
        self.assertEqual(texts('a'), ['again'])

    def test_archived_session_shows_only_while_running(self):
        app_session('a', isArchived=True)
        server.hub.library.scan()
        self.assertTrue(session('a')['online'])
        mod('a', 'event', {'kind': 'bye'})
        self.assertIsNone(session('a'))

    def connect_page(self, address=None, user=None):
        with mock.patch.object(server, 'config', lambda: {'awayHost': address} if address else {}), \
                mock.patch.object(server, 'account', lambda: {'user': user} if user else {}), mock.patch.dict(os.environ):
            os.environ.pop('PHONE_REMOTE_HOST', None)
            server.write_links()
        path = os.path.join(server.HOME, 'connect.html')
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        with open(path, encoding='utf-8') as f:
            return f.read()

    def test_connect_page_says_what_to_do_next(self):
        self.assertIn('先设置 Tailscale', self.connect_page())
        self.assertIn('先设置登录密码', self.connect_page('mac.example'))
        page = self.connect_page('mac.example', '<admin>')
        self.assertEqual(page.count('<svg'), 1)
        self.assertIn(f'http://mac.example:{server.PORT}', page)
        self.assertIn('&lt;admin&gt;', page)
        self.assertNotIn(server.PHONE_KEY, page)
        self.assertNotIn('{{', page)
        for path in server.PAGES:
            self.assertNotIn('{{', req(path)[1])
        self.assertEqual(req('/connect.html')[0], 404)

    def test_address_updates_without_restart(self):
        self.addCleanup(self.forget_account)
        self.set_account('admin', 'correct horse')
        with mock.patch.object(server, 'config', lambda: {'awayHost': '100.64.0.5'}):
            old = json.loads(phone('/about')[1])['card']
            with mock.patch.object(address, 'https', lambda port: 'https://my-mac.example.ts.net'):
                new = json.loads(phone('/about')[1])['card']
        self.assertIn('class="url">http://100.64.0.5:', old)
        self.assertIn('class="url">https://my-mac.example.ts.net<', new)
        self.assertIn('也可以用 http://100.64.0.5:', new)
        with open(os.path.join(server.HOME, 'connect.html'), encoding='utf-8') as f:
            self.assertIn(new, f.read())  # 电脑上的连接页一起更新


if __name__ == '__main__':
    unittest.main()
