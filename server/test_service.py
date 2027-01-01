# SPDX-License-Identifier: AGPL-3.0-or-later
"""python3 server/test_service.py"""
import contextlib, io, os, plistlib, sys, tempfile, unittest
from unittest import mock

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import service  # noqa: E402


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

    def test_link_follows_the_address(self):
        with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOME': tempfile.mkdtemp()}):
            import server
            path = os.path.join(server.HOME, 'phone-link.txt')
            for host in ('10.0.0.1', '10.0.0.2'):
                with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOST': host}):
                    server.write_links()
                with open(path) as f:
                    self.assertTrue(f.read().startswith(f'http://{host}:'))

    def test_away_address_can_be_https(self):
        home = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOME': home, 'PHONE_REMOTE_HOST': '10.0.0.1'}):
            import server
        import install
        with mock.patch.multiple(install, CONFIG=os.path.join(home, 'config.json'), show_page=lambda: None), \
                mock.patch.object(install.service, 'install'), mock.patch.object(server, 'HOME', home), \
                mock.patch.dict(os.environ, {'PHONE_REMOTE_HOST': '10.0.0.1'}):
            for given, want in (('https://my-mac.example.ts.net/', 'https://my-mac.example.ts.net/#'),
                                ('https://a.example:8443', 'https://a.example:8443/#'), ('100.64.0.5', f'http://100.64.0.5:{server.PORT}/#')):
                install.away(given)
                server.write_links()
                with open(os.path.join(home, 'phone-link.txt')) as f:
                    self.assertEqual(f.read().split('\n')[1], want + server.PHONE_KEY)
            for bad in ('http://100.64.0.5', 'https://a.example/path', 'https://a b', 'javascript:alert(1)', 'https://a.example/"><b>'):
                with self.assertRaises(SystemExit):
                    install.away(bad)


if __name__ == '__main__':
    unittest.main()
