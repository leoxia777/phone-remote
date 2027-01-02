# SPDX-License-Identifier: AGPL-3.0-or-later
"""手机网页和各会话里的 mod 之间的本地服务。只转发，不替用户做任何批准决定。"""
import glob, gzip, hashlib, hmac, html, json, os, re, secrets, shutil, subprocess, sys, threading, time, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import library, models, qr

HERE = os.path.dirname(os.path.abspath(__file__))
# 密钥和配置都在用户目录，不进仓库；mod 读的是同一个文件夹
HOME = os.environ.get('PHONE_REMOTE_HOME') or os.path.join(os.path.expanduser('~'), '.phone-remote')
FILES = os.path.join(HOME, 'files')
ANSWER_SECONDS = 240      # 等手机点按的最长时间，超时就只剩电脑上的弹窗
PHONE_SEEN_SECONDS = 40   # 这段时间内没有手机页面开着，就不等手机
ONLINE_SECONDS = 6
WAKE_SECONDS = 30         # 唤醒会话最多等这么久，之后撤回消息，免得以后突然冒出来
KEEP_ITEMS = 300
MAX_FILE = 200_000_000
KEEP_FILES = 7 * 86400
SETTINGS = ('model', 'effort')
CAN_WAKE = sys.platform in ('darwin', 'win32')
HAS_DESKTOP = CAN_WAKE or bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
PAGES = {'/': 'index.html', '/setup': 'setup.html', '/manage': 'manage.html'}
# 浏览器能直接看、又不会运行脚本的类型；其他一律只能下载
PREVIEW = {
    'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'gif': 'image/gif', 'webp': 'image/webp',
    'heic': 'image/heic', 'pdf': 'application/pdf', 'mp4': 'video/mp4', 'mov': 'video/quicktime',
    'm4a': 'audio/mp4', 'mp3': 'audio/mpeg', 'wav': 'audio/wav',
    **dict.fromkeys(('txt', 'md', 'log', 'csv', 'json'), 'text/plain; charset=utf-8'),
}


def config():
    path = os.path.join(HOME, 'config.json')
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def key(name, make=lambda: secrets.token_urlsafe(24)):
    path = os.path.join(HOME, name)
    if not os.path.exists(path):
        os.makedirs(HOME, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(make())
    with open(path) as f:
        return f.read().strip()


def scramble(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600_000).hex()


def account():
    """手机登录用的账号，只存密码的哈希。还没设置过就是空的。"""
    path = os.path.join(HOME, 'account.json')
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


PORT = int(config().get('port', 18787))
MOD_KEY = key('mod.key')
PHONE_KEY = key('phone.key')
login_lock = threading.Lock()
TRIES, PAUSE = 5, 300         # 同一台设备连续输错几次，就停几秒不让再试
SETUP_SECONDS = 1800          # 设置密码的页面多久没用就失效
ASKS, ASK_GAP = 3, 60         # 忘记密码：半小时内最多在电脑上弹几次页面，两次至少隔几秒


class Misses:
    """记着每台设备连续输错了几次。"""
    def __init__(self):
        self.by_ip = {}

    def wait(self, ip):
        count, at = self.by_ip.get(ip, (0, 0))
        return max(0, at + PAUSE - time.time()) if count and count % TRIES == 0 else 0

    def add(self, ip):
        if len(self.by_ip) > 1000:
            self.by_ip = {k: v for k, v in self.by_ip.items() if v[1] > time.time() - PAUSE}
        self.by_ip[ip] = (self.by_ip.get(ip, (0, 0))[0] + 1, time.time())

    def clear(self, ip):
        self.by_ip.pop(ip, None)


misses = Misses()
asked = []   # 最近几次“忘记密码”的时间


def setup_key():
    """设置密码用的一次性凭证，在用户目录里；没有或过期了就是空的。"""
    path = os.path.join(HOME, 'setup.key')
    try:
        with open(path) as f:
            return f.read().strip() if time.time() - os.path.getmtime(path) < SETUP_SECONDS else ''
    except FileNotFoundError:
        return ''


def change_phone_key():
    """换掉密钥，已经登录的手机全部退出。"""
    global PHONE_KEY
    write_private('phone.key', secrets.token_urlsafe(24))
    PHONE_KEY = key('phone.key')


def save_account(data):
    """保存账号密码，不合格就返回 False。改密码时旧手机全部退出。"""
    user, password = str(data.get('user', '')).strip(), str(data.get('password', ''))
    if not re.fullmatch(r'\S{1,32}', user) or not 8 <= len(password) <= 200:
        return False
    if account():
        change_phone_key()
    salt = secrets.token_hex(16)
    write_private('account.json', json.dumps({'user': user, 'salt': salt, 'hash': scramble(password, salt)}))
    misses.by_ip.clear()
    asked.clear()
    write_links()
    return True


def page(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f, open(os.path.join(HERE, 'base.css'), encoding='utf-8') as css:
        return f.read().replace('{{style}}', css.read())


def safe_name(name):
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]', '_', str(name)).strip(' .')
    stem, dot, end = name.rpartition('.')
    return (f'{stem[:100]}.{end[:16]}' if dot else name[:100]) or 'file'


def file_dir(sid, fid):
    if not re.fullmatch(r'[\w-]+', sid or '') or not re.fullmatch(r'[ucp][\w-]{10,}', fid or ''):
        return None
    return os.path.join(FILES, sid, fid)


def file_in(folder):
    names = os.listdir(folder) if folder and os.path.isdir(folder) else []
    return os.path.join(folder, names[0]) if names else None


def file_item(sid, fid):
    """文件夹名第一个字母是方向：p 手机发来的，c Claude 发来的，u 刚上传还没发出去的。"""
    path = file_in(file_dir(sid, fid))
    if not path:
        return None
    name, info = os.path.basename(path), os.stat(path)
    return {'kind': 'file', 'name': name, 'size': info.st_size, 'at': info.st_mtime,
            'source': 'phone' if fid[0] == 'p' else 'claude',
            'url': f'/file/{sid}/{fid}/{urllib.parse.quote(name)}'}


def past(sid):
    folder = os.path.join(FILES, sid)
    files = [file_item(sid, fid) for fid in (os.listdir(folder) if os.path.isdir(folder) else []) if fid[0] in 'pc']
    return sorted(library.history(sid) + [f for f in files if f], key=lambda i: i['at'])


def wake(row):
    """让桌面 App 打开这个会话，它会启动会话进程；不抢走电脑上正在用的窗口。"""
    if not can_wake(row):
        return False
    url = f"claude://claude.ai/epitaxy/{row['local']}"
    if sys.platform == 'win32':
        os.startfile(url)
        return True
    return subprocess.run(['open', '-g', url], capture_output=True).returncode == 0


def can_wake(row):
    return bool(CAN_WAKE and row and re.fullmatch(r'local_[\w-]+', row['local']))


class Hub:
    def __init__(self):
        self.cv = threading.Condition()
        self.boot, self.rev, self.next_id = secrets.token_hex(4), 0, 0
        self.sessions, self.usage = {}, []
        self.library, self.phone_seen = library.Library(), 0.0
        self.models = models.Models(HOME)
        self.rows, self.moved = {}, 0  # 会话编号 -> (列表里这一行, 第几版变的)；成员第几版变的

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

    def is_online(self, s):
        return bool(s) and time.time() - s['seen'] < ONLINE_SECONDS

    def start(self, sid, items, **fields):
        """登记一个会话，历史以电脑上的会话记录为准。"""
        old = self.sessions.get(sid)
        row = self.library.rows.get(sid) or {}
        s = self.sessions[sid] = {
            'id': sid, 'cwd': row.get('cwd', ''), 'source': row.get('source', 'app'), 'state': 'idle',
            'seen': 0.0, 'at': row.get('at') or time.time(), 'items': [],
            'inbox': old['inbox'] if old else [], 'live': None, 'asks': {},
            # 模型和强度：能换哪些；正在换的；mod 说现在是什么；手机上选过什么。后两个带着当时 App 记的值
            'can': [], 'sent': set(), **{k: dict(old[k]) if old else {} for k in ('switch', 'now', 'picked')}, **fields,
        }
        for ask in (old['asks'] if old else {}).values():
            ask['answer'] = ask['answer'] or 'elsewhere'
        at = s['at']
        for i in items:
            self.add(s, i['kind'], **{k: v for k, v in i.items() if k not in ('kind', 'at')})
        for m in s['inbox']:  # 还没被取走的话，记录里不会有；文件已经在上面了
            if m['text']:
                self.add(s, 'user', text=m['text'], source='phone')
        s['at'] = at
        self.bump()
        return s

    def hello(self, sid, data, items):
        cwd = str(data.get('cwd', ''))
        source = 'app' if data.get('entrypoint') == 'claude-desktop' else 'cli'
        s = self.start(sid, items, cwd=cwd, source=source, state=data.get('state') or 'idle', seen=time.time())
        s['can'] = [n for n in SETTINGS if n in (data.get('settings') or [])] if source == 'app' else []
        for name in s['can']:
            # App 不知道手机上换过，会话重新启动后会用回原来的，这里再换一次；之后在 App 里换过就不管了
            value, saved = s['picked'].get(name, ('', None))
            s['now'].pop(name, None)
            self.observe(s, name, data.get(name))
            if name not in s['switch'] and saved == self.saved(sid, name) and value != data.get(name):
                s['switch'][name] = value
        if s['can']:
            self.models.learn(os.path.dirname(library.APP_DIR), self.wake_up)

    def wake_up(self):
        with self.cv:
            self.bump()

    def saved(self, sid, name):
        return (self.library.rows.get(sid) or {}).get(name, '')

    def observe(self, s, name, value):
        if isinstance(value, str) and value:
            s['now'][name] = (value, self.saved(s['id'], name))

    def setting(self, sid, name):
        """电脑上又换了别的，就以电脑上的为准。"""
        value, saved = (self.sessions.get(sid) or {'now': {}})['now'].get(name, ('', None))
        return value if saved == self.saved(sid, name) else self.saved(sid, name)

    def menu(self):
        used = {r['model'] for r in self.library.rows.values() if r['source'] == 'app'}
        return self.models.menu(used | {self.setting(sid, 'model') for sid in self.sessions})

    def allows(self, sid, name, value):
        menu = self.menu()
        if name == 'model':
            return value in [m['id'] for m in menu]
        now = self.setting(sid, 'model')
        return name == 'effort' and value in next((m['efforts'] for m in menu if m['id'] == now), models.EFFORTS)

    def switched(self, s, name, value, problem):
        want = s['switch'].pop(name, None)
        s['sent'].discard(name)
        self.observe(s, name, value)
        paid = re.match(r'(.+?) uses usage credits', problem)
        if name == 'model' and want:
            self.models.set_paid(want, bool(paid))
        if not problem and name in s['now']:
            s['picked'][name] = s['now'][name]
            return self.bump()
        s['picked'].pop(name, None)
        self.add(s, 'note', text=f'{paid[1]} 要用额外额度。先在电脑的 Claude 里选一次并同意，之后手机上就能换' if paid
                 else f"{'模型' if name == 'model' else '强度'}没有换成：{problem}")

    def show_sent(self, s, message):
        for fid in message['files']:
            item = file_item(s['id'], fid)
            if item:
                self.add(s, **{k: v for k, v in item.items() if k != 'at'})
        if message['text']:
            self.add(s, 'user', text=message['text'], source='phone')

    def give_up(self, sid, message):
        with self.cv:
            s = self.sessions.get(sid)
            if s and message in s['inbox']:
                s['inbox'].remove(message)
                self.add(s, 'note', text='没有送达，这条消息已撤回。会话在电脑上开着但还没加载 phone-remote 时会这样，'
                                         '退出再打开 Claude App 后重发')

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
            for name in SETTINGS:
                self.observe(s, name, e.get(name))
                if e.get(name) and name in s['picked'] and s['picked'][name][0] != e[name]:
                    del s['picked'][name]  # 后来在电脑上用命令换过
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
        elif kind == 'file':
            item = file_item(s['id'], str(e.get('id')))
            if item:
                self.add(s, **{k: v for k, v in item.items() if k != 'at'})
        elif kind in SETTINGS:
            self.switched(s, kind, e.get('value'), str(e.get('problem') or ''))
        elif kind == 'bye':
            s['seen'] = 0.0
            self.bump()

    @staticmethod
    def said(s, text):
        last = next((i for i in reversed(s['items']) if i['kind'] == 'claude'), None)
        return last is not None and last['text'].strip() == text.strip()

    def listed(self):
        """电脑上所有没归档的会话，加上正在运行但还没写进文件的。"""
        rows = self.library.rows
        shown = [sid for sid, r in rows.items() if not r['side'] or self.is_online(self.sessions.get(sid))]
        extra = [sid for sid, s in self.sessions.items() if sid not in rows and self.is_online(s)]
        return [self.summary(sid) for sid in [*shown, *extra]]

    def changes(self, after):
        """列表里 after 之后变过的行；有会话增减时，再给出现有的全部编号。外网慢，不能每次都传整个列表。"""
        now = {r['id']: r for r in self.listed()}
        is_moved = now.keys() != self.rows.keys()
        changed = {sid for sid, r in now.items() if sid not in self.rows or self.rows[sid][0] != r}
        if changed or is_moved:
            rev = self.bump()
            self.moved = rev if is_moved else self.moved
            self.rows = {sid: (r, rev if sid in changed else self.rows[sid][1]) for sid, r in now.items()}
        return [r for r, rev in self.rows.values() if rev > after], list(now) if self.moved > after else None

    def summary(self, sid):
        s, row = self.sessions.get(sid) or {}, self.library.rows.get(sid) or {}
        items, is_online = s.get('items', []), self.is_online(s)
        cwd = s.get('cwd') or row.get('cwd', '')
        folder = re.split(r'[/\\]', cwd.rstrip('/\\'))[-1]
        project = row['project'] if row else library.project_of(cwd)
        last = next((i for i in reversed(items) if i['kind'] in ('user', 'claude')), None)
        return {
            'id': sid, 'title': row.get('title') or folder or '未命名会话',
            'project': project, 'pinned': row.get('pinned', False), 'group': row.get('group', ''), 'parent': row.get('parent', ''),
            'model': self.setting(sid, 'model'), 'effort': self.setting(sid, 'effort'),
            'can': s['can'] if is_online else [], 'switch': dict(s['switch']) if is_online else {},
            'source': row.get('source') or s.get('source'), 'online': is_online,
            'state': s.get('state', 'idle') if is_online else 'idle',
            'at': max(s.get('at', 0), row.get('at', 0)), 'can_send': is_online or can_wake(row),
            'asks': sum(1 for a in s.get('asks', {}).values() if not a['answer']),
            'last': last['text'][:90] if last else '',
            'first': items[0]['id'] if items else None,  # 更早的条目手机应丢弃；None 是全部丢弃
        }


hub = Hub()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'phone-remote'
    sys_version = ''

    def log_message(self, *_):
        pass

    def reply(self, code, body=b'', kind='text/plain; charset=utf-8', is_page=False):
        body = body.encode() if isinstance(body, str) else body
        is_packed = is_page and len(body) > 1000 and 'gzip' in self.headers.get('Accept-Encoding', '')
        if is_packed:
            body = gzip.compress(body, 6)
        if code >= 400:
            self.close_connection = True
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        if is_packed:
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def has(self, want):
        return hmac.compare_digest(self.headers.get('X-Key', '').encode(), want.encode())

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
        if path in PAGES:
            return self.reply(200, page(PAGES[path]), 'text/html; charset=utf-8', is_page=True)
        if path.startswith('/file/'):
            return self.send_file(path.split('/')[2:])
        if path == '/mod/next':
            return self.from_mod(path, {}) if self.has(MOD_KEY) else self.reply(403)
        if path == '/sessions':  # 给安装程序检查用，不算手机在看
            if not self.has(PHONE_KEY):
                return self.reply(403)
            with hub.cv:
                return self.reply(200, json.dumps(hub.listed(), ensure_ascii=False), 'application/json')
        if path == '/about':
            return self.about() if self.has(PHONE_KEY) else self.reply(403)
        if path == '/feed':
            q = dict(urllib.parse.parse_qsl(query))
            return self.feed(q) if self.has(PHONE_KEY) else self.reply(403)
        self.reply(404)

    do_HEAD = do_GET

    def do_POST(self):
        path, _, query = self.path.partition('?')
        is_mod = path.startswith('/mod/')
        if path not in ('/login', '/setup', '/forgot') and not self.has(MOD_KEY if is_mod else PHONE_KEY):
            return self.reply(403)
        if path in ('/upload', '/mod/file'):
            return self.receive(dict(urllib.parse.parse_qsl(query)), is_mod)
        try:
            data = self.body()
        except ValueError:
            return self.reply(400)
        if path == '/login':
            return self.login(data)
        if path == '/setup':
            return self.set_account(data)
        if path == '/forgot':
            return self.forgot()
        self.from_mod(path, data) if is_mod else self.from_phone(path, data)

    def login(self, data):
        ip, user, password = self.client_address[0], str(data.get('user', '')), str(data.get('password', ''))
        with login_lock:  # 一次只验一个
            wait, saved = misses.wait(ip), account()
            if wait:
                return self.reply(429, str(int(wait / 60) + 1))
            if not saved:
                return self.reply(409)
            is_user = hmac.compare_digest(user.strip().lower().encode(), saved['user'].lower().encode())
            if hmac.compare_digest(scramble(password[:200], saved['salt']), saved['hash']) and is_user:
                misses.clear(ip)
                return self.reply(200, PHONE_KEY)
            misses.add(ip)
        self.reply(403)

    def set_account(self, data):
        """在电脑上设置或重设登录账号。凭证在用户目录里，用一次就作废，所以只有能操作这台电脑的人能设。"""
        with login_lock:
            want = setup_key()
            if not (want and hmac.compare_digest(str(data.get('key', '')).encode(), want.encode())):
                return self.reply(403)
            if not save_account(data):
                return self.reply(400)
            os.remove(os.path.join(HOME, 'setup.key'))
            self.reply(200, PHONE_KEY)  # 这个浏览器直接登录，进管理页

    def forgot(self):
        """谁都可以点忘记密码，但设置页只在电脑的桌面上打开，凭证不告诉手机。"""
        if self.headers.get('Content-Type') != 'application/json':
            return self.reply(400)  # 别的网站发不出这个类型的跨站请求，免得它们让电脑弹页面
        if not HAS_DESKTOP:
            return self.reply(501)
        with login_lock:
            now = time.time()
            asked[:] = [t for t in asked if now - t < SETUP_SECONDS]
            wait = max(asked[-1] + ASK_GAP - now if asked else 0, asked[0] + SETUP_SECONDS - now if len(asked) >= ASKS else 0)
            if wait > 0:
                return self.reply(429, str(int(wait / 60) + 1))
            if not setup_key():  # 还有效就接着用，免得正在填的那一页失效
                write_private('setup.key', secrets.token_urlsafe(24))
            if not webbrowser.open(f'http://127.0.0.1:{PORT}/setup?asked#{setup_key()}'):
                return self.reply(501)
            asked.append(now)
        self.reply(200)

    def about(self):
        """管理页上显示的内容。"""
        with hub.cv:
            rows = hub.listed()
        self.reply(200, json.dumps({'user': account().get('user', ''), 'card': card(), 'version': version(), 'total': len(rows),
                                    'online': sum(r['online'] for r in rows)}, ensure_ascii=False), 'application/json')

    def receive(self, q, is_mod):
        """收文件。手机一次传完；mod 每次只能读几 MB，带着上次返回的 id 接着传。"""
        sid = self.headers.get('X-Session', '') if is_mod else q.get('sid', '')
        size, fid = int(self.headers.get('Content-Length') or 0), q.get('id')
        folder = file_dir(sid, fid or ('c' if is_mod else 'u') + secrets.token_urlsafe(16))
        path = file_in(folder) if fid else folder and os.path.join(folder, safe_name(q.get('name', '')))
        if not path or (fid and not is_mod):
            return self.reply(400)
        if size + (os.path.getsize(path) if fid else 0) > MAX_FILE:
            return self.reply(413)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), 'wb') as f:
            while size > 0:
                part = self.rfile.read(min(size, 1 << 20))
                if not part:
                    break
                f.write(part)
                size -= len(part)
        if size:  # 传到一半断了
            shutil.rmtree(folder, ignore_errors=True)
            return self.reply(400)
        self.reply(200, os.path.basename(folder))

    def send_file(self, parts):
        # 地址里有猜不到的编号，只出现在已登录手机的会话里，所以不再验密钥，这样系统自带的预览和下载才能用
        path = file_in(file_dir(*parts[:2])) if len(parts) == 3 else None
        if not path:
            return self.reply(404)
        name, size = os.path.basename(path), os.path.getsize(path)
        kind = PREVIEW.get(name.rpartition('.')[2].lower())
        want = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        start, end = 0, size - 1
        if want and any(want.groups()):  # iPhone 播视频必须支持分段
            if want[1]:
                start, end = int(want[1]), min(int(want[2] or end), end)
            else:
                start = max(0, size - int(want[2]))
            if start > end:
                return self.reply(416)
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', kind or 'application/octet-stream')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Disposition',
                         f"{'inline' if kind else 'attachment'}; filename*=UTF-8\'\'{urllib.parse.quote(name)}")
        self.end_headers()
        if self.command == 'HEAD':
            return
        left = end - start + 1
        with open(path, 'rb') as f:
            f.seek(start)
            while left > 0:
                part = f.read(min(left, 1 << 18))
                if not part:
                    break
                self.wfile.write(part)
                left -= len(part)

    def from_mod(self, path, data):
        sid = self.headers.get('X-Session', '')
        if path == '/mod/hello' and sid:
            items = past(sid)
            with hub.cv:
                hub.hello(sid, data, items)
            return self.reply(200)
        with hub.cv:
            s = hub.sessions.get(sid)
            if not hub.is_online(s):  # 没登记过，或断开过：重新登记，补上中间漏掉的
                return self.reply(409, 'hello first')
            s['seen'] = time.time()
            if path == '/mod/next':
                name = next((n for n in s['switch'] if n not in s['sent']), None)
                if name:  # 先换模型和强度，再发后面的消息
                    s['sent'].add(name)
                    return self.reply(200, json.dumps({'set': name, 'value': hub.models.alias(s['switch'][name])}))
                if not s['inbox']:
                    return self.reply(200)
                m = s['inbox'].pop(0)
                files = [os.path.relpath(p, HOME).replace(os.sep, '/')
                         for p in (file_in(file_dir(sid, fid)) for fid in m['files']) if p]
                return self.reply(200, json.dumps({'text': m['text'], 'files': files}, ensure_ascii=False))
            if path == '/mod/event':
                hub.event(s, data)
                return self.reply(200)
        if path == '/mod/approve':
            return self.approve(s, data)
        self.reply(404)

    def feed(self, q):
        hub.phone_seen = time.time()
        is_same, sid = q.get('boot') == hub.boot, q.get('sid')  # sid 是手机正打开的会话，- 是在看列表
        after = int(q.get('after') or 0) if is_same else 0
        since = int(q.get('since') or 0) if is_same and sid != '-' else 0  # 这个会话的内容，手机收到了第几版
        is_behind = sid not in (None, '-') and since < after
        with hub.cv:
            if after and not is_behind:
                hub.cv.wait_for(lambda: hub.rev > after, timeout=5)
        time.sleep(0.12)  # 流式文字攒一下再发
        with hub.cv:
            rows, ids = hub.changes(after if sid else 0)
            if sid:
                items = [i for i in (hub.sessions.get(sid) or {'items': []})['items'] if i['rev'] > since]
            else:  # 更新前就开着的旧页面，要完整的列表和所有会话的内容
                items = [i for x in rows if x['id'] in hub.sessions for i in hub.sessions[x['id']]['items'] if i['rev'] > after]
            menu = {'menu': hub.menu()} if sid not in (None, '-') else {}
            out = {**menu, 'boot': hub.boot, 'rev': hub.rev, 'usage': hub.usage, 'sessions': rows, 'ids': ids, 'groups': hub.library.groups, 'items': items}
            body = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
        self.reply(200, body, 'application/json', is_page=True)

    def from_phone(self, path, data):
        sid = str(data.get('sid'))
        if path == '/away':  # 页面切到后台，批准立刻只走电脑
            hub.phone_seen = 0.0
            return self.reply(200)
        if path in ('/password', '/kick'):  # 已登录的手机本来就能让 Claude 操作电脑，不再问旧密码；它自己换上新密钥，不用重新登录
            with login_lock:
                if path == '/kick':
                    change_phone_key()
                elif not save_account(data):
                    return self.reply(400)
                return self.reply(200, PHONE_KEY)
        if path == '/open':
            return self.reply(200) if self.open(sid) else self.reply(404)
        if path == '/send':
            return self.send(sid, data)
        if path == '/set':
            name, value = data.get('name'), data.get('value')
            with hub.cv:
                s = hub.sessions.get(sid)
                if not hub.is_online(s) or name not in s['can'] or name in s['switch'] or not hub.allows(sid, name, value):
                    return self.reply(409)
                s['switch'][name] = value
                hub.bump()
                return self.reply(200)
        if path == '/decide':
            with hub.cv:
                ask = (hub.sessions.get(sid) or {'asks': {}})['asks'].get(data.get('ask'))
                if not ask or ask['answer'] or data.get('decision') not in ('allow', 'deny'):
                    return self.reply(409)
                ask['answer'] = data['decision']
                hub.bump()
                return self.reply(200)
        self.reply(404)

    @staticmethod
    def open(sid):
        """手机点开一个会话：没在运行的从电脑上的记录里读。"""
        with hub.cv:
            s = hub.sessions.get(sid)
            if hub.is_online(s) or (s and s['inbox']):
                return s
            if sid not in hub.library.rows:
                return None
        items = past(sid)
        with hub.cv:
            s = hub.sessions.get(sid)
            return s if hub.is_online(s) else hub.start(sid, items)

    def send(self, sid, data):
        text, files = str(data.get('text') or '').strip()[:8000], data.get('files') or []
        if not isinstance(files, list) or not (text or files) or not self.open(sid):
            return self.reply(409)
        sent = []
        for fid in files[:20]:
            folder = file_dir(sid, str(fid))
            if not folder or fid[0] != 'u' or not file_in(folder):
                return self.reply(409)
            sent.append(('p' + fid[1:], folder))
        with hub.cv:
            row, is_online = hub.library.rows.get(sid), hub.is_online(hub.sessions[sid])
        if not is_online and not wake(row):
            return self.reply(409)
        for fid, folder in sent:
            os.rename(folder, file_dir(sid, fid))
        message = {'text': text, 'files': [fid for fid, _ in sent]}
        with hub.cv:
            s = hub.sessions[sid]
            s['inbox'].append(message)
            s['live'] = None
            hub.show_sent(s, message)
        timer = threading.Timer(WAKE_SECONDS, hub.give_up, (sid, message))
        timer.daemon = True
        timer.start()
        self.reply(200)

    def approve(self, s, data):
        if time.time() - hub.phone_seen > PHONE_SEEN_SECONDS:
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


def write_private(name, text):
    path = os.path.join(HOME, name)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            if f.read() == text:
                return
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        f.write(text)


def version():
    path = os.path.join(os.path.dirname(HERE), 'plugin', '.claude-plugin', 'plugin.json')
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)['version']
    except FileNotFoundError:
        return ''


def page_url(place):
    """可以只填 Tailscale 地址，也可以填 tailscale serve 给的 https 网址，它会转发到本机端口。"""
    return place.rstrip('/') if place.startswith('https://') else f'http://{place}:{PORT}'


def card():
    """手机要打开的网址和登录账号；还差什么就提示先做什么。"""
    place, user = config().get('awayHost') or os.environ.get('PHONE_REMOTE_HOST'), account().get('user')
    if not place:
        return ('<section class="card"><h3>先设置 Tailscale</h3><ol><li>在电脑上装好 <a href="https://pkgs.tailscale.com/stable/">Tailscale</a> 并登录。</li>'
                '<li>对 Claude 说“帮我填上 phone-remote 的 Tailscale 地址”，或者自己再运行一次 <code>install.py</code>。</li></ol></section>')
    if not user:
        return ('<section class="card"><h3>先设置登录密码</h3><p>对 Claude 说“设置 phone-remote 密码”，'
                '或者自己运行 <code>install.py password</code>。</p></section>')
    url = html.escape(page_url(place))
    return (f'<div class="card link"><div><h3>手机打开这个网址</h3><p class="url">{url}</p>'
            f'<p class="grey small">不想手动输入，就用手机相机扫二维码。它只是网址，打开后仍要登录。</p>'
            f'<h3>登录账号</h3><p class="url">{html.escape(user)}</p></div>{qr.svg(page_url(place))}</div>')


def write_links():
    """连接页写进用户目录里的文件，不从网络上提供。"""
    write_private('connect.html', page('connect.html').replace('{{manage}}', f'http://127.0.0.1:{PORT}/manage').replace('{{card}}', card()))


def forget_old_files():
    for folder in glob.glob(os.path.join(FILES, '*', '*')):
        if time.time() - os.path.getmtime(folder) > KEEP_FILES:
            shutil.rmtree(folder, ignore_errors=True)


def every(seconds, work):
    def loop():
        while True:
            time.sleep(seconds)
            try:
                work()
            except (OSError, ValueError):
                pass  # 网络没好、文件正在写：下一轮再来
    threading.Thread(target=loop, daemon=True).start()


def rescan():
    if hub.library.scan():
        with hub.cv:
            hub.bump()


if __name__ == '__main__':
    write_links()
    hub.library.scan()
    every(5, rescan)
    every(3600, forget_old_files)
    print(f"phone-remote 已启动，端口 {PORT}。手机连接页在 {os.path.join(HOME, 'connect.html')}", flush=True)
    server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()
