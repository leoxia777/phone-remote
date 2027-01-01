# SPDX-License-Identifier: AGPL-3.0-or-later
"""python3 server/test_mod.py"""
import contextlib, io, json, os, tempfile, unittest
from unittest import mock

import mod


class T(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.a, self.b = (os.path.join(self.home, 'code', n) for n in 'ab')
        for p in (self.a, self.b):
            os.makedirs(p)
        with open(os.path.join(self.home, '.claude.json'), 'w') as f:
            json.dump({'projects': {self.a: {}, self.b: {}, '/gone': {}, self.home: {}}}, f)
        env = {k: v for k, v in os.environ.items() if k != 'CLAUDE_CONFIG_DIR'}
        for p in (mock.patch.object(mod, 'USER_HOME', self.home), mock.patch.dict(os.environ, env, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def run_it(self, *args):
        """返回 (是否成功, 全部输出)"""
        out = io.StringIO()
        out.reconfigure = lambda **_: None
        with mock.patch('sys.argv', ['mod.py', *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                mod.main()
            except SystemExit as e:
                return e.code in (0, None), out.getvalue() + str(e.code)
        return True, out.getvalue()

    def has(self, folder):
        return os.path.exists(os.path.join(folder, '.claude/skills/phone-remote/hooks/register.ts'))

    def test_everywhere_then_project_is_refused(self):
        self.assertTrue(self.run_it('install')[0])
        ok, text = self.run_it('install', '--project', self.a)
        self.assertFalse(ok)
        self.assertIn(mod.user_target(), text)
        self.assertTrue(self.has(self.home) and not self.has(self.a))

    def test_project_then_everywhere_lists_each_one(self):
        for p in (self.a, self.b):
            self.assertTrue(self.run_it('install', '--project', p)[0])
        ok, text = self.run_it('install')
        self.assertFalse(ok)
        self.assertTrue(self.a in text and self.b in text and not self.has(self.home))
        self.assertTrue(self.run_it('install', '--replace')[0])
        self.assertEqual([self.has(p) for p in (self.home, self.a, self.b)], [True, False, False])

    def test_installing_again_updates(self):
        self.run_it('install')
        extra = os.path.join(mod.user_target(), 'old.ts')
        open(extra, 'w').close()
        self.assertTrue(self.run_it('install')[0])
        self.assertTrue(self.has(self.home) and not os.path.exists(extra))

    def test_same_version_is_not_copied_again(self):
        self.run_it('install')
        path = os.path.join(mod.user_target(), 'hooks/register.ts')
        os.utime(path, (1, 1))
        os.makedirs(os.path.join(mod.user_target(), '.claude-plugin/types'))  # Claude Code 加载后会生成
        ok, text = self.run_it('install')
        self.assertTrue(ok and '没有重装' in text and os.stat(path).st_mtime == 1)
        self.assertNotIn('不是最新的', self.run_it('status')[1])
        with open(path, 'a') as f:
            f.write('// 旧版')
        self.assertIn('不是最新的', self.run_it('status')[1])
        self.run_it('install')
        self.assertTrue(mod.is_current(mod.user_target()))

    def test_parent_folder_counts(self):
        self.run_it('install', '--project', os.path.dirname(self.a))
        self.assertFalse(self.run_it('install', '--project', self.a)[0])

    def test_link_is_dropped_but_its_source_stays(self):
        os.makedirs(os.path.join(self.a, '.claude/skills'))
        os.symlink(mod.SOURCE, mod.project_target(self.a))
        self.assertFalse(self.run_it('install')[0])
        self.assertTrue(self.run_it('install', '--replace')[0])
        self.assertFalse(os.path.lexists(mod.project_target(self.a)))
        self.assertTrue(os.path.exists(os.path.join(mod.SOURCE, 'hooks/register.ts')))

    def test_someone_elses_folder_is_left_alone(self):
        os.makedirs(mod.user_target())
        keep = os.path.join(mod.user_target(), 'notes.md')
        open(keep, 'w').close()
        self.assertFalse(self.run_it('install')[0])
        self.assertTrue(os.path.exists(keep))

    def test_status_reports_a_conflict_made_by_hand(self):
        self.assertIn('还没有安装', self.run_it('status')[1])
        self.run_it('install', '--project', self.a)
        self.assertTrue(self.run_it('status')[0])
        os.makedirs(mod.user_target())
        self.assertFalse(self.run_it('status')[0])

    def test_uninstall(self):
        self.assertFalse(self.run_it('uninstall')[0])
        self.run_it('install')
        self.assertTrue(self.run_it('uninstall')[0])
        self.assertFalse(self.has(self.home))


if __name__ == '__main__':
    unittest.main()
