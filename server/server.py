# SPDX-License-Identifier: AGPL-3.0-or-later
"""手机网页和各会话里的 mod 之间的本地服务。只转发，不替用户做任何批准决定。"""
import glob, hmac, json, os, secrets, socket, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
# 密钥和配置都在用户目录，不进仓库；mod 读的是同一个文件夹
HOME = os.environ.get('PHONE_REMOTE_HOME') or os.path.join(os.path.expanduser('~'), '.phone-remote')
APP_DATA = {
    'darwin': os.path.expanduser('~/Library/Application Support'),
    'win32': os.environ.get('APPDATA', ''),
}.get(sys.platform, os.path.expanduser('~/.config'))
APP_SESSIONS = os.path.join(APP_DATA, 'Claude', 'claude-code-sessions', '**', 'local_*.json')
ANSWER_SECONDS = 240      # 等手机点按的最长时间，超时就只剩电脑上的弹窗
PHONE_SEEN_SECONDS = 40   # 这段时间内没有手机页面开着，就不等手机
ONLINE_SECONDS = 6
KEEP_ITEMS = 300


def config():
    path = os.path.join(HOME, 'config.json')
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def key(name):
    path = os.path.join(HOME, name)
    if not os.path.exists(path):
        os.makedirs(HOME, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(secrets.token_urlsafe(24))
    with open(path) as f:
        return f.read().strip()


PORT = int(config().get('port', 18787))
MOD_KEY = key('mod.key')
DEVICES = {'phone': {'key': key('phone.key'), 'seen': 0.0}}


def can_see(device, session):
    """这台设备能不能看到这个会话。列表、消息、发送、批准都只问这里。
    现在只有一台手机，全部可见；以后按 session['cwd'] 给两台手机分别划范围。"""
    return True


class Hub:
    def __init__(self):
        self.cv = threading.Condition()
        self.boot, self.rev, self.next_id = secrets.token_hex(4), 0, 0
        self.sessions, self.usage = {}, []
        self.titles, self.titles_at = {}, 0.0

    # 以下方法都在持有 cv 时调用
    def bump(self):
        self.rev += 1
        self.cv.notify_all()
        return self.rev

    def add(self, s, kind, **fields):
        self.next_id += 1
        item = {'id': self.next_id, 'sid': s['id'], 'kind': kind, 'rev': self.bump(), **fields}
        s['items'].append(item)
        del s['items'][:-KEEP_ITEMS]
        s['at'] = time.time()
        return item

    def hello(self, sid, data):
        old = self.sessions.get(sid)
        s = self.sessions[sid] = {
            'id': sid, 'cwd': str(data.get('cwd', '')), 'state': data.get('state') or 'idle',
            'seen': time.time(), 'at': old['at'] if old else time.time(), 'items': [],
            'inbox': old['inbox'] if old else [], 'live': None, 'asks': {},
        }
        for ask in (old['asks'] if old else {}).values():
            ask['answer'] = ask['answer'] or 'elsewhere'
        at = s['at']
        for m in data.get('history', []):
            if m.get('kind') in ('user', 'claude', 'tool'):
                self.add(s, m['kind'], text=str(m.get('text', '')), old=True)
        s['at'] = at
        self.bump()

    def event(self, s, e):
        kind = e.get('kind')
        if kind == 'delta':
            if s['live'] is None:
                s['live'] = self.add(s, 'claude', text='')
            s['live']['text'] += e['text']
            s['live']['rev'] = self.bump()
        elif kind == 'user':
            s['live'] = None
            self.add(s, 'user', text=e['text'], source=e.get('from'))
        elif kind == 'tool':
            s['live'] = None
            self.add(s, 'tool', text=e['text'])
        elif kind == 'reply':
            if s['live'] is None and e.get('text') and not self.said(s, e['text']):
                self.add(s, 'claude', text=e['text'])
            s['live'] = None
            if e.get('reason') != 'answer':
                self.add(s, 'note', text='这一轮没有正常结束')
        elif kind == 'state':
            s['state'] = e['status']
            if e['status'] != 'waiting':
                for ask in s['asks'].values():
                    ask['answer'] = ask['answer'] or 'elsewhere'
            self.bump()
        elif kind == 'usage':
            self.usage = e['rateLimits']
            self.bump()
        elif kind == 'note':
            self.add(s, 'note', text=e['text'])
        elif kind == 'bye':
            s['seen'] = 0.0
            self.bump()

    @staticmethod
    def said(s, text):
        last = next((i for i in reversed(s['items']) if i['kind'] == 'claude'), None)
        return last is not None and last['text'].strip() == text.strip()

    def title(self, s):
        # 标题在桌面 App 自己的文件里，格式可能随版本变；读不到就用目录名
        if time.time() - self.titles_at > 5:
            self.titles_at = time.time()
            for path in glob.glob(APP_SESSIONS, recursive=True):
                try:
                    with open(path) as f:
                        d = json.load(f)
                    self.titles[d['cliSessionId']] = d['title']
                except (OSError, ValueError, KeyError):
                    pass
        return self.titles.get(s['id']) or os.path.basename(s['cwd']) or '未命名会话'

    def summary(self, s):
        last = next((i for i in reversed(s['items']) if i['kind'] in ('user', 'claude')), None)
        return {
            'id': s['id'], 'title': self.title(s), 'folder': os.path.basename(s['cwd']),
            'online': time.time() - s['seen'] < ONLINE_SECONDS, 'state': s['state'], 'at': s['at'],
            'asks': sum(1 for a in s['asks'].values() if not a['answer']),
            'last': last['text'][:90] if last else '',
            'first': s['items'][0]['id'] if s['items'] else self.next_id + 1,  # 更早的条目手机应丢弃
        }


hub = Hub()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_):
        pass

    def reply(self, code, body=b'', kind='text/plain; charset=utf-8'):
        body = body.encode() if isinstance(body, str) else body
        if code >= 400:
            self.close_connection = True
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def has(self, want):
        return hmac.compare_digest(self.headers.get('X-Key', '').encode(), want.encode())

    def device(self):
        for d in DEVICES.values():
            if self.has(d['key']):
                return d
        self.reply(403, 'key')
        return None

    def body(self):
        size = int(self.headers.get('Content-Length') or 0)
        if size > 4_000_000:
            raise ValueError('too large')
        data = json.loads(self.rfile.read(size) or b'{}')
        if not isinstance(data, dict):
            raise ValueError('not an object')
        return data

    def do_GET(self):
        path, _, query = self.path.partition('?')
        if path == '/':
            with open(os.path.join(HERE, 'index.html'), 'rb') as f:
                return self.reply(200, f.read(), 'text/html; charset=utf-8')
        if path == '/mod/inbox':
            return self.from_mod(path, {}) if self.has(MOD_KEY) else self.reply(403)
        if path == '/feed':
            d = self.device()
            return self.feed(d, dict(p.split('=', 1) for p in query.split('&') if '=' in p)) if d else None
        self.reply(404)

    def do_POST(self):
        is_mod = self.path.startswith('/mod/')
        if is_mod and not self.has(MOD_KEY):
            return self.reply(403)
        d = None if is_mod else self.device()
        if not is_mod and not d:
            return
        try:
            data = self.body()
        except ValueError:
            return self.reply(400)
        self.from_mod(self.path, data) if is_mod else self.from_phone(d, self.path, data)

    def from_mod(self, path, data):
        sid = self.headers.get('X-Session', '')
        with hub.cv:
            if path == '/mod/hello' and sid:
                hub.hello(sid, data)
                return self.reply(200)
            s = hub.sessions.get(sid)
            if not s:
                return self.reply(409, 'hello first')
            was_online = time.time() - s['seen'] < ONLINE_SECONDS
            s['seen'] = time.time()
            if not was_online:
                hub.bump()
            if path == '/mod/inbox':
                return self.reply(200, s['inbox'].pop(0) if s['inbox'] else '')
            if path == '/mod/event':
                hub.event(s, data)
                return self.reply(200)
        if path == '/mod/approve':
            return self.approve(s, data)
        self.reply(404)

    def feed(self, d, q):
        d['seen'] = time.time()
        after = int(q.get('after') or 0) if q.get('boot') == hub.boot else 0
        with hub.cv:
            if after:
                hub.cv.wait_for(lambda: hub.rev > after, timeout=5)
        time.sleep(0.12)  # 流式文字攒一下再发
        with hub.cv:
            mine = [s for s in hub.sessions.values() if can_see(d, s)]
            out = {
                'boot': hub.boot, 'rev': hub.rev, 'usage': hub.usage,
                'sessions': [hub.summary(s) for s in mine],
                'items': [i for s in mine for i in s['items'] if i['rev'] > after],
            }
            body = json.dumps(out, ensure_ascii=False)
        self.reply(200, body, 'application/json')

    def from_phone(self, d, path, data):
        if path == '/away':  # 页面切到后台，批准立刻只走电脑
            d['seen'] = 0.0
            return self.reply(200)
        with hub.cv:
            s = hub.sessions.get(data.get('sid'))
            if not s or not can_see(d, s):
                return self.reply(404)
            if path == '/send':
                text = str(data.get('text', '')).strip()[:8000]
                if not text or time.time() - s['seen'] > ONLINE_SECONDS:
                    return self.reply(409)
                s['inbox'].append(text)
                s['live'] = None
                hub.add(s, 'user', text=text, source='phone')
                return self.reply(200)
            if path == '/decide':
                ask = s['asks'].get(data.get('ask'))
                if not ask or ask['answer'] or data.get('decision') not in ('allow', 'deny'):
                    return self.reply(409)
                ask['answer'] = data['decision']
                hub.bump()
                return self.reply(200)
        self.reply(404)

    def approve(self, s, data):
        if not any(can_see(d, s) and time.time() - d['seen'] < PHONE_SEEN_SECONDS for d in DEVICES.values()):
            return self.reply(504, 'no phone')
        ask, box = secrets.token_hex(8), {'answer': None}
        with hub.cv:
            s['asks'][ask] = box
            item = hub.add(s, 'ask', ask=ask, tool=data.get('tool'), input=data.get('input'), answer=None)
            hub.cv.wait_for(lambda: box['answer'], timeout=ANSWER_SECONDS)
            box['answer'] = box['answer'] or 'timeout'
            s['asks'].pop(ask, None)
            item['answer'] = box['answer']
            item['rev'] = hub.bump()
        self.reply(200, box['answer']) if box['answer'] in ('allow', 'deny') else self.reply(504, box['answer'])


def lan_ip():
    if sys.platform == 'darwin':  # 直接问各块网卡，避免拿到 VPN 的虚拟地址
        for n in range(10):
            got = subprocess.run(['ipconfig', 'getifaddr', f'en{n}'], capture_output=True, text=True).stdout.strip()
            if got:
                return got
        return '127.0.0.1'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))  # 只查本机会走哪个地址，不会真的发包
            return s.getsockname()[0]
        except OSError:
            return '127.0.0.1'


if __name__ == '__main__':
    link = os.path.join(HOME, 'phone-link.txt')
    with open(link, 'w') as f:
        f.write(f"http://{lan_ip()}:{PORT}/#{DEVICES['phone']['key']}\n")
    os.chmod(link, 0o600)
    # 链接里有密钥，只写进文件，不打到日志里
    print(f'phone-remote 已启动，端口 {PORT}。手机链接在 {link}', flush=True)
    server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()
