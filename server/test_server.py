# SPDX-License-Identifier: AGPL-3.0-or-later
"""python3 server/test_server.py"""
import json, os, tempfile, threading, time, unittest, urllib.error, urllib.request

os.environ['PHONE_REMOTE_HOME'] = tempfile.mkdtemp()
import server  # noqa: E402

httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
httpd.daemon_threads = True
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = f'http://127.0.0.1:{httpd.server_port}'


def req(path, body=None, key=None, sid=None):
    r = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode())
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
    return req(path, body, server.DEVICES['phone']['key'])


def feed(q=''):
    return json.loads(phone('/feed' + q)[1])


class T(unittest.TestCase):
    def setUp(self):
        server.hub.__init__()
        server.can_see = lambda d, s: True
        server.DEVICES['phone']['seen'] = 0.0
        for sid in ('a', 'b'):
            mod(sid, 'hello', {'cwd': f'/x/{sid}', 'history': [{'kind': 'user', 'text': f'old {sid}'}]})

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
        self.assertEqual(req('/mod/approve', {}, server.DEVICES['phone']['key'], 'a')[0], 403)
        self.assertEqual(mod('new', 'inbox')[0], 409)

    def test_messages_go_to_one_session(self):
        self.assertEqual(phone('/send', {'sid': 'a', 'text': 'hi'})[0], 200)
        self.assertEqual(mod('b', 'inbox')[1], '')
        self.assertEqual(mod('a', 'inbox')[1], 'hi')
        self.assertEqual(mod('a', 'inbox')[1], '')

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

    def test_closed_session_takes_no_message(self):
        mod('a', 'event', {'kind': 'bye'})
        self.assertFalse(next(s for s in feed()['sessions'] if s['id'] == 'a')['online'])
        self.assertEqual(phone('/send', {'sid': 'a', 'text': 'hi'})[0], 409)

    def test_hidden_session_is_hidden_everywhere(self):
        server.can_see = lambda d, s: s['cwd'] != '/x/b'
        f = feed()
        self.assertEqual([s['id'] for s in f['sessions']], ['a'])
        self.assertEqual({i['sid'] for i in f['items']}, {'a'})
        self.assertEqual(phone('/send', {'sid': 'b', 'text': 'x'})[0], 404)
        self.assertEqual(phone('/decide', {'sid': 'b', 'ask': 'x', 'decision': 'allow'})[0], 404)
        self.assertEqual(mod('b', 'approve', {'tool': 'Bash'})[0], 504)

    def test_restart_replaces_history(self):
        mod('a', 'hello', {'cwd': '/x/a', 'history': [{'kind': 'user', 'text': 'again'}]})
        f = feed()
        first = next(s for s in f['sessions'] if s['id'] == 'a')['first']
        self.assertEqual([i['text'] for i in f['items'] if i['sid'] == 'a' and i['id'] >= first], ['again'])


if __name__ == '__main__':
    unittest.main()
