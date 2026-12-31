# SPDX-License-Identifier: AGPL-3.0-or-later
"""读 Claude 自己存在电脑上的会话：桌面 App 的和终端的。只读，不改。
这些文件没有公开的格式约定，可能随版本变；读不懂的就跳过。"""
import datetime, glob, json, os, re, sys

CLAUDE_DIR = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
PROJECTS_DIR = os.environ.get('CLAUDE_PROJECTS_DIR') or os.path.join(CLAUDE_DIR, 'projects')
APP_DATA = {
    'darwin': os.path.expanduser('~/Library/Application Support'),
    'win32': os.environ.get('APPDATA', ''),
}.get(sys.platform, os.path.expanduser('~/.config'))
APP_DIR = os.environ.get('CLAUDE_SESSIONS_DIR') or os.path.join(APP_DATA, 'Claude', 'claude-code-sessions')
TERMINAL = ('cli', 'claude-vscode')  # 人自己开的；sdk-* 是脚本调用的，不列出来
MAX_TERMINAL = 100
EDGE = 64_000            # 找标题时只读文件头尾
TAIL = 3_000_000         # 看历史时只读文件末尾
HISTORY = 150


def edge(path):
    with open(path, 'rb') as f:
        head = f.read(EDGE)
        size = f.seek(0, os.SEEK_END)
        f.seek(max(EDGE, size - EDGE) if size > EDGE else size)
        return head, f.read()


def rows_of(data):
    for line in data.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # 头尾被截断的行
        if isinstance(row, dict):
            yield row


def clean(text):
    """去掉引擎加在消息外面的说明文字，只留人说的话。"""
    text = re.sub(r'<system-reminder>.*?</system-reminder>', '', text, flags=re.S)
    text = re.sub(r'^\s*The [\w-]+ plugin sent a message:\n', '', text)
    text = re.sub(r'\n+This is how Claude Code surfaces a prompt a plugin submits.*$', '', text, flags=re.S)
    text = re.sub(r'\n+手机上传的文件：\n(- .*\n?)+$', '', text).strip()
    return '' if re.match(r'<[a-z][\w-]*[ >]', text) else text[:6000]


def describe(tool, data):
    data = data if isinstance(data, dict) else {}
    names = ('description', 'command', 'file_path', 'pattern', 'url', 'query')
    what = next((data[n] for n in names if isinstance(data.get(n), str)), '')
    return f'{tool}：{what[:160]}' if what else tool


def stamp(row):
    try:
        return datetime.datetime.fromisoformat(row['timestamp'].replace('Z', '+00:00')).timestamp()
    except (KeyError, ValueError, AttributeError):
        return 0.0


def items_of(row):
    if row.get('isSidechain') or row.get('isMeta') or row.get('isCompactSummary'):
        return
    kind, message = row.get('type'), row.get('message') or {}
    content = message.get('content')
    blocks = [{'type': 'text', 'text': content}] if isinstance(content, str) else content or []
    if kind == 'attachment' and (row.get('attachment') or {}).get('type') == 'queued_command':
        prompt = row['attachment'].get('prompt')  # 回复途中插进来的话
        kind, blocks = 'user', [{'type': 'text', 'text': prompt}] if isinstance(prompt, str) else prompt or []
    if kind not in ('user', 'assistant'):
        return
    for block in blocks:
        if block.get('type') == 'text':
            text = clean(block.get('text') or '')
            if text:
                extra = {'source': 'phone'} if (row.get('origin') or {}).get('name') == 'phone-remote' else {}
                yield {'kind': 'user' if kind == 'user' else 'claude', 'text': text, 'at': stamp(row), **extra}
        elif block.get('type') == 'tool_use':
            yield {'kind': 'tool', 'text': describe(block.get('name'), block.get('input')), 'at': stamp(row)}


def transcript(sid):
    return next(iter(glob.glob(os.path.join(PROJECTS_DIR, '*', glob.escape(sid) + '.jsonl'))), None)


def history(sid):
    path = transcript(sid)
    if not path:
        return []
    with open(path, 'rb') as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - TAIL))
        data = f.read()
    items, at = [i for row in rows_of(data) for i in items_of(row)][-HISTORY:], 0.0
    for i in items:  # 有的行没写时间，跟着上一条
        at = i['at'] = max(at, i['at'])
    return items


class Library:
    def __init__(self):
        self.rows = {}
        self.archived = set()
        self.entries = {}  # 会话记录的路径 -> 从哪里开的，只读一次
        self.details = {}  # 路径 -> (修改时间, 标题, 文件夹)

    def scan(self):
        """重新扫一遍，返回列表有没有变化。"""
        app, archived = {}, set()
        for path in glob.glob(os.path.join(APP_DIR, '**', 'local_*.json'), recursive=True):
            try:
                with open(path, encoding='utf-8') as f:
                    d = json.load(f)
                sid = d['cliSessionId']
                if d.get('isArchived'):
                    archived.add(sid)
                app[sid] = {'id': sid, 'source': 'app', 'title': d.get('title') or '', 'cwd': d.get('cwd') or '',
                            'at': (d.get('lastActivityAt') or 0) / 1000, 'local': d.get('sessionId') or ''}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        rows = [r for sid, r in app.items() if sid not in archived]
        rows += self.terminal(app)
        new = {r['id']: r for r in rows}
        is_changed = new != self.rows or archived != self.archived
        self.rows, self.archived = new, archived
        return is_changed

    def terminal(self, app):
        found = []
        for path in glob.glob(os.path.join(PROJECTS_DIR, '*', '*.jsonl')):
            sid = os.path.basename(path)[:-6]
            if sid in app:
                continue
            try:
                if path not in self.entries:
                    head = edge(path)[0]
                    entry = next((r['entrypoint'] for r in rows_of(head) if r.get('entrypoint')), None)
                    if entry is None:
                        continue  # 刚建的文件可能还没写到，下次再看
                    self.entries[path] = entry
                if self.entries[path] in TERMINAL:
                    found.append((os.path.getmtime(path), sid, path))
            except OSError:
                pass
        rows = []
        for at, sid, path in sorted(found, reverse=True)[:MAX_TERMINAL]:
            try:
                if self.details.get(path, (0,))[0] != at:
                    self.details[path] = (at, *self.detail(path))
            except OSError:
                continue
            _, title, cwd = self.details[path]
            rows.append({'id': sid, 'source': 'cli', 'title': title, 'cwd': cwd, 'at': at, 'local': ''})
        return rows

    @staticmethod
    def detail(path):
        title = first = cwd = ''
        for part in edge(path):
            for row in rows_of(part):
                title = row.get('customTitle') or row.get('aiTitle') or title
                cwd = cwd or row.get('cwd') or ''
                if not first:
                    first = next((i['text'] for i in items_of(row) if i['kind'] == 'user'), '')
        return title or first.split('\n')[0][:40], cwd
