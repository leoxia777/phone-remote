# SPDX-License-Identifier: AGPL-3.0-or-later
"""python3 server/test_service.py"""
import contextlib, io, json, os, plistlib, subprocess, sys, tempfile, time, unittest
from unittest import mock

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import address, service  # noqa: E402


class T(unittest.TestCase):
    def test_mac_plist(self):
        p = plistlib.loads(service.mac_plist())
        self.assertTrue(p['RunAtLoad'] and p['KeepAlive'])
        self.assertEqual(p['ProgramArguments'][1], service.SERVER)
        self.assertEqual(p['EnvironmentVariables'], {'PHONE_REMOTE_HOME': service.HOME})

    def test_windows_script_quotes_paths(self):
        with mock.patch.object(service, 'SERVER', r"C:\it's mine\server.py"):
            script = service.windows_script('install')
        self.assertIn("""-Argument '"C:\\it''s mine\\server.py"'""", script)
        self.assertLess(script.index('Unregister-ScheduledTask'), script.index('Register-ScheduledTask -TaskName phone-remote -Action'))

    def test_windows_uninstall_registers_nothing(self):
        self.assertNotIn('New-ScheduledTask', service.windows_script('uninstall'))

    def test_installs_again_only_when_something_changed(self):
        home, ran = tempfile.mkdtemp(), []
        up = lambda: bool(ran) and ran[-1] == 'install'
        with mock.patch.multiple(service, HOME=home, STAMP=os.path.join(home, 'installed'), runner=lambda: ran.append,
                                 is_up=up, is_registered=up), mock.patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(service.install())
            self.assertFalse(service.install())
            self.assertEqual(ran, ['uninstall', 'install'])
            with open(os.path.join(home, 'config.json'), 'w') as f:
                f.write('{"awayHost": "100.64.0.5"}')
            self.assertTrue(service.install())          # 改了配置
            self.assertTrue(service.install(is_forced=True))  # 换了密钥
            ran.append('uninstall')                     # 停了
            self.assertTrue(service.install())
            service.uninstall()
            self.assertFalse(os.path.exists(service.STAMP))

    def urls(self, saved, serve, ip='100.64.0.5'):
        """serve 是 tailscale serve status --json 的输出，None 表示查不到。"""
        said = {'serve': serve if serve is None or isinstance(serve, str) else json.dumps(serve), 'ip': ip and ip + '\n'}
        with mock.patch.object(address, 'ask', lambda *args: said[args[0]]):
            return address.urls(saved, 18787)

    def test_https_is_found_by_itself(self):
        def serve(place='my-mac.example.ts.net:443', proxy='http://127.0.0.1:18787', path='/', https=True):
            return {'TCP': {place.split(':')[1]: {'HTTPS': https}}, 'Web': {place: {'Handlers': {path: {'Proxy': proxy}}}}}
        new, old = 'https://my-mac.example.ts.net', 'http://100.64.0.5:18787'
        self.assertEqual(self.urls('100.64.0.5', serve()), [new, old])
        self.assertEqual(self.urls(None, serve()), [new])
        self.assertEqual(self.urls('100.64.0.5', serve('my-mac.example.ts.net:8443')), [new + ':8443', old])
        self.assertEqual(self.urls('https://old-name.example.ts.net', serve()), [new, old])   # 电脑改了名
        # 别的程序在用、只转发一个子路径、没有加密：都不是我们的
        for other in ({}, serve(proxy='http://127.0.0.1:3000'), serve(path='/x'), serve(https=False), {'Web': {'a:443': {}}}):
            self.assertEqual(self.urls('100.64.0.5', other), [old])
            self.assertEqual(self.urls('https://my-mac.example.ts.net', other), [old])        # 填过，后来关了
        for broken in (None, '', 'not json', '[]'):                                            # 查不到，就照填的来
            self.assertEqual(self.urls('100.64.0.5', broken), [old])
            self.assertEqual(self.urls(new, broken, None), [new])
        self.assertEqual(self.urls('https://phone.example.com/', serve()), ['https://phone.example.com'])  # 自己配的
        self.assertEqual(self.urls(None, {}), [])

    def test_address_survives_without_tailscale(self):
        with mock.patch.object(address, 'PATHS', ()), mock.patch.object(address.shutil, 'which', return_value=None):
            self.assertEqual((address.ip(), address.https(1), address.urls('100.64.0.5', 1)), (None, None, ['http://100.64.0.5:1']))
        with mock.patch.object(address, 'PATHS', ()), mock.patch.object(address.shutil, 'which', return_value=sys.executable), \
                mock.patch.object(address.subprocess, 'run', side_effect=subprocess.TimeoutExpired('tailscale', 3)):
            self.assertIsNone(address.ip())

    def test_addresses(self):
        home = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOME': home}):
            import server
        import install
        there = mock.patch.multiple(install.service, HOME=home, install=lambda: None)
        with there, mock.patch.multiple(install, CONFIG=os.path.join(home, 'config.json'), show_page=lambda: None), \
                mock.patch.object(server, 'HOME', home), mock.patch.object(server, 'account', lambda: {'user': 'admin'}), \
                mock.patch.object(address, 'ask', lambda *args: None):
            for given, want in (('https://my-mac.example.ts.net/', 'https://my-mac.example.ts.net<'),
                                ('https://a.example:8443', 'https://a.example:8443<'), ('100.64.0.5', f'http://100.64.0.5:{server.PORT}<')):
                install.away(given)
                self.assertIn(f'>{want}', server.card())
            install.away('off')
            with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOST': '100.64.0.6'}):  # Docker 用环境变量
                self.assertIn('http://100.64.0.6:', server.card())
            for bad in ('http://100.64.0.5', 'https://a.example/path', 'https://a b', 'javascript:alert(1)', 'https://a.example/"><b>'):
                with self.assertRaises(SystemExit):
                    install.away(bad)

    def test_install_finds_the_address_and_asks_for_a_password_once(self):
        import install
        home, asked = tempfile.mkdtemp(), []
        account = os.path.join(home, 'account.json')
        with mock.patch.multiple(install.service, HOME=home, install=lambda: None), mock.patch.object(install.mod, 'install', return_value=False), \
                mock.patch.multiple(install, CONFIG=os.path.join(home, 'config.json'), ACCOUNT=account, set_password=lambda: asked.append(1)), mock.patch.object(address, 'ip', lambda: '100.64.0.5'), \
                contextlib.redirect_stdout(io.StringIO()):
            install.install()
            self.assertEqual(install.config(), {'awayHost': '100.64.0.5'})
            with open(os.path.join(home, 'where')) as f:
                self.assertTrue(os.path.exists(os.path.join(f.read().strip(), 'install.py')))
            open(account, 'w').close()
            with mock.patch.object(address, 'ip', side_effect=AssertionError):  # 填过就不再查
                install.install()
        self.assertEqual(asked, [1])

    @unittest.skipUnless(sys.platform == 'darwin', '只在 macOS 上自动重启会话')
    def test_reload_ends_only_idle_app_sessions(self):
        import reload
        root = tempfile.mkdtemp()
        os.mkdir(os.path.join(root, 'sessions'))
        children = {}

        def session(name, **row):
            child = children[name] = subprocess.Popen(['sleep', '60'])
            self.addCleanup(lambda: (child.kill(), child.wait()))
            row = {'pid': child.pid, 'sessionId': name, 'kind': 'interactive', 'entrypoint': 'claude-desktop', 'status': 'idle',
                   'statusUpdatedAt': 0, 'procStart': reload.processes()[child.pid][1], **row}
            with open(os.path.join(root, 'sessions', f'{child.pid}.json'), 'w') as f:
                json.dump(row, f)

        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': root}), \
                mock.patch.object(reload.service, 'sessions', lambda: [{'id': 'ready', 'online': True}]):
            for name in ('idle', 'ready', 'shell'):
                session(name)
            session('busy', status='busy')
            session('just', statusUpdatedAt=time.time() * 1000)
            session('cli', entrypoint='cli')
            session('reused', procStart='Fri Jan  1 00:00:00 2021')
            pid = {name: child.pid for name, child in children.items()}
            todo = reload.missing('app')
            self.assertEqual(set(todo), {pid[n] for n in ('idle', 'shell', 'busy', 'just')})
            self.assertEqual(set(reload.missing('cli')), {pid['cli']})
            now = reload.processes()
            now[1 << 30] = (pid['shell'], 'Fri Jan 1 00:00:00 2100', 'npm run dev')  # 后台还在跑命令
            now[2 << 30] = (pid['idle'], 'Fri Jan 1 00:00:00 2100', f'/bin/sh -c {reload.WATCHER}')
            with mock.patch.object(reload, 'processes', lambda: now):
                left = reload.step(todo)
            self.assertEqual(set(left), {pid[n] for n in ('shell', 'busy', 'just')})
            self.assertEqual(children['idle'].wait(5), -15)
            session('busy')  # 忙完了
            left = reload.step({**left, children['busy'].pid: reload.running()[children['busy'].pid]['procStart']})
            self.assertEqual(children['busy'].wait(5), -15)
            self.assertEqual(children['shell'].wait(5), -15)
            self.assertTrue(all(children[n].poll() is None for n in ('just', 'cli', 'ready', 'reused')))


if __name__ == '__main__':
    unittest.main()
