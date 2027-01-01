# SPDX-License-Identifier: AGPL-3.0-or-later
"""模型选单：每个系列现在的版本问 Claude Code 自己，不写死在代码里。"""
import glob, json, os, re, subprocess, threading

ORDER = ('opus', 'sonnet', 'fable', 'haiku')  # 和桌面 App 的选单一样
EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']
FULL = re.compile(r'claude-[a-z]+(-\d+)+')


def engine_in(app_data):
    """桌面 App 自带的 Claude Code，取最新的。-vm 里的是给虚拟机用的，跑不了。"""
    found = [p for folder in ('*', '*/*') for end in ('claude.app/Contents/MacOS/claude', 'claude.exe', 'claude')
             for p in glob.glob(os.path.join(glob.escape(app_data), 'claude-code*', folder, end))
             if os.path.isfile(p) and 'claude-code-vm' not in p]
    return max(found, key=os.path.getmtime, default=None)


def ask(engine, home):
    """启动一次 Claude Code 只打个招呼，它会列出可用的模型。用单独的空配置，不登录，不花额度。"""
    os.makedirs(home, mode=0o700, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'ANTHROPIC'))}
    run = subprocess.Popen([engine, '-p', '--verbose', '--input-format', 'stream-json', '--output-format', 'stream-json'],
                           cwd=home, env={**env, 'CLAUDE_CONFIG_DIR': home}, stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    timer = threading.Timer(20, run.kill)
    timer.start()
    try:
        run.stdin.write(b'{"type":"control_request","request_id":"1","request":{"subtype":"initialize"}}\n')
        run.stdin.flush()
        for line in run.stdout:
            row = json.loads(line)
            if row.get('type') == 'control_response':
                return read((row['response'].get('response') or {}).get('models') or [])
    finally:
        timer.cancel()
        run.kill()
        run.communicate()
    return []


def read(rows):
    found = {r['value']: {'id': r['resolvedModel'], 'alias': r['value'], 'efforts': r.get('supportedEffortLevels') or []}
             for r in rows if r.get('value') in ORDER and FULL.fullmatch(r.get('resolvedModel') or '')}
    return [found[name] for name in ORDER if name in found]


class Models:
    def __init__(self, home):
        self.home, self.known, self.asked = home, [], None
        self.file = os.path.join(home, 'paid-models.json')
        try:
            with open(self.file) as f:
                self.paid = set(json.load(f))
        except (OSError, ValueError):
            self.paid = set()

    def learn(self, app_data, done):
        """换了版本才重新问。"""
        engine = engine_in(app_data)
        version = engine and (engine, os.path.getmtime(engine))
        if version == self.asked:
            return
        self.asked = version

        def work():
            try:
                self.known = ask(engine, os.path.join(self.home, 'engine')) or self.known
            except (OSError, ValueError, KeyError, TypeError):
                return  # 问不到就只列用过的
            done()
        threading.Thread(target=work, daemon=True).start()

    def set_paid(self, model, is_paid):
        """要额外额度的模型没有现成的标记，被拒绝过才知道。"""
        if is_paid == (model in self.paid):
            return
        self.paid = self.paid | {model} if is_paid else self.paid - {model}
        with open(self.file, 'w') as f:
            json.dump(sorted(self.paid), f)

    def menu(self, used):
        used = sorted(sorted(m for m in used if FULL.fullmatch(m)), key=lambda m: [int(n) for n in re.findall(r'\d+', m)], reverse=True)
        main = [{'id': m['id'], 'efforts': m['efforts']} for m in self.known]
        for name in ORDER if not main else ():
            main += [{'id': m, 'efforts': EFFORTS} for m in [m for m in used if m.split('-')[1] == name][:1]]
        ids = {m['id'] for m in main}
        rows = main + [{'id': m, 'efforts': EFFORTS, 'more': True} for m in used if m not in ids]
        return [{**m, 'paid': True} if m['id'] in self.paid else m for m in rows]

    def alias(self, model):
        """用系列名切换不用联网核对型号。"""
        return next((m['alias'] for m in self.known if m['id'] == model), model)
