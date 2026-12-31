# SPDX-License-Identifier: AGPL-3.0-or-later
"""python3 server/test_service.py"""
import os, plistlib, unittest
from unittest import mock

import service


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

    def test_link_follows_the_address(self):
        import tempfile
        with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOME': tempfile.mkdtemp()}):
            import server
            path = os.path.join(server.HOME, 'phone-link.txt')
            for host in ('10.0.0.1', '10.0.0.2'):
                with mock.patch.dict(os.environ, {'PHONE_REMOTE_HOST': host}):
                    server.write_links()
                with open(path) as f:
                    self.assertTrue(f.read().startswith(f'http://{host}:'))


if __name__ == '__main__':
    unittest.main()
