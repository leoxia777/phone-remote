#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""一条命令装好 phone-remote。macOS 用 python3，Windows 用 py。

python3 install.py               安装或更新：装 mod、装本地服务、查 Tailscale 地址、设置登录密码；已经做好的会跳过
python3 install.py status        检查每一步是否正常
python3 install.py connect       打开手机连接页，上面有网址和二维码
python3 install.py password      设置或重设手机登录密码，在浏览器里输入；重设后所有手机要重新登录
python3 install.py reload        让安装前就开着的 App 会话也能用手机操作，安装时会自动做（只支持 macOS）
python3 install.py away 地址     自动查到的 Tailscale 地址不对时，手动填；填 off 去掉
                                 开了 HTTPS 就填完整网址，比如 https://my-mac.example.ts.net
python3 install.py reset         手机丢了：换掉密钥和密码，清空收发过的文件副本
python3 install.py uninstall     移除 mod 和本地服务
"""
import getpass, json, os, re, secrets, shutil, subprocess, sys, time, urllib.request, webbrowser

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'server'))
sys.dont_write_bytecode = True
import mod, reload, service  # noqa: E402

PAGE = os.path.join(service.HOME, 'connect.html')
CONFIG = os.path.join(service.HOME, 'config.json')
ACCOUNT = os.path.join(service.HOME, 'account.json')
TAILSCALE = ('/Applications/Tailscale.app/Contents/MacOS/Tailscale', r'C:\Program Files\Tailscale\tailscale.exe')


def show_page():
    for _ in range(20):  # 服务启动后才会写这个文件
        if os.path.exists(PAGE):
            break
        time.sleep(0.25)
    else:
        sys.exit('还没有手机连接页，先运行安装')
    webbrowser.open('file:///' + PAGE.replace(os.sep, '/').lstrip('/'))
    print(f'手机连接页已在浏览器打开：{PAGE}')


def write(name, text):
    os.makedirs(service.HOME, mode=0o700, exist_ok=True)
    path = os.path.join(service.HOME, name)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        f.write(text)


def tailscale_ip():
    """这台电脑的 Tailscale 地址；没装、没登录就是 None。"""
    for path in (shutil.which('tailscale'), *TAILSCALE):
        if path and os.path.exists(path):
            try:
                got = subprocess.run([path, 'ip', '-4'], capture_output=True, text=True, timeout=10).stdout.split()
            except (OSError, subprocess.TimeoutExpired):
                continue
            if got and re.fullmatch(r'100(\.\d{1,3}){3}', got[0]):
                return got[0]


def save_address(host):
    data = config()
    data.pop('awayHost', None)
    if host:
        data['awayHost'] = host
    write('config.json', json.dumps(data, ensure_ascii=False, indent=2))


def install(is_replace=False):
    is_mod_new = mod.install(None, is_replace)
    write('where', os.path.dirname(os.path.abspath(__file__)) + '\n')
    for name in ('code', 'phone-link.txt'):  # 旧版本的连接码和链接，已经不用了
        if os.path.exists(os.path.join(service.HOME, name)):
            os.remove(os.path.join(service.HOME, name))
    if not config().get('awayHost'):
        ip = tailscale_ip()
        if ip:
            save_address(ip)
            print(f'查到了这台电脑的 Tailscale 地址：{ip}')
        else:
            print('没有查到 Tailscale 地址。在电脑上装好 Tailscale 并登录，再运行一次这个命令。')
    service.install()
    if not os.path.exists(ACCOUNT):
        set_password()
    else:
        print('登录密码已经设置过。要看手机打开的网址，运行 install.py connect。')
    if is_mod_new:
        reload_sessions()


def set_password():
    """密码在浏览器里输入，不经过命令行，也不经过 Claude。打开页面要用一次性的凭证。"""
    if sys.platform in ('darwin', 'win32'):
        service.install()
    if not service.is_up():
        sys.exit('本地服务没有运行，先启动它')
    key = secrets.token_urlsafe(24)
    write('setup.key', key)
    if webbrowser.open(f'http://127.0.0.1:{service.port()}/setup#{key}'):
        print('已在电脑的浏览器里打开设置密码的页面，请在那里输入账号和密码，30 分钟内有效。')
    elif sys.stdin.isatty():  # 没有桌面的 Linux，就在终端里输入
        user = input('账号（直接回车用 admin）：').strip() or 'admin'
        password = getpass.getpass('密码，至少 8 位：')
        if password != getpass.getpass('再输一次：'):
            sys.exit('两次输入的密码不一样，请重新运行')
        ask = urllib.request.Request(f'http://127.0.0.1:{service.port()}/setup',
                                     data=json.dumps({'key': key, 'user': user, 'password': password}).encode())
        try:
            urllib.request.urlopen(ask, timeout=10).close()
        except urllib.error.HTTPError:
            sys.exit('没有保存：账号不能有空格，最多 32 个字；密码要 8 到 200 位')
        print('设置好了')
    else:
        sys.exit('没能打开浏览器，请自己在终端里运行 install.py password')


def reload_sessions():
    if sys.platform != 'darwin':
        return print('安装前就开着的会话，要重新打开才能用手机操作：App 请完全退出再打开，终端请退出后用 claude --resume 打开。')
    reload.start()
    print('安装前就开着的 App 会话，会在空闲时自动重新加载，正在忙的等它做完，不用退出 App。')
    if reload.missing('cli'):
        time.sleep(8)  # 服务可能刚重启，已经有 mod 的会话还没连上来
    if reload.missing('cli'):
        print('有终端会话是安装前打开的，请退出后用 claude --resume 重新打开。')


def status():
    service.status()
    if service.is_up():
        rows = service.sessions()
        print(f"Tailscale 地址：{config().get('awayHost') or '没有填'}")
        print(f"登录密码：{'已设置' if os.path.exists(ACCOUNT) else '还没有设置，运行 install.py password'}")
        print(f"会话：共 {len(rows)} 个，其中 {sum(r['online'] for r in rows)} 个正在运行并已连上")
    mod.status()


def config():
    if not os.path.exists(CONFIG):
        return {}
    with open(CONFIG, encoding='utf-8') as f:
        return json.load(f)


def away(host):
    if host != 'off' and not re.fullmatch(r'[A-Za-z0-9.-]{1,50}|https://[A-Za-z0-9.-]{1,50}(:\d{1,5})?/?', host):
        sys.exit('填地址本身，比如 100.64.0.5，不带 http:// 和端口；或者填完整的 HTTPS 网址，比如 https://my-mac.example.ts.net')
    save_address(None if host == 'off' else host)
    service.install()
    show_page()


def reset():
    for name in ('phone.key', 'account.json'):
        path = os.path.join(service.HOME, name)
        if os.path.exists(path):
            os.remove(path)
    shutil.rmtree(os.path.join(service.HOME, 'files'), ignore_errors=True)  # 旧手机上还留着文件地址
    service.install(is_forced=True)
    print('所有手机都已退出，收发过的文件副本也已清空。')
    set_password()


def uninstall():
    if os.path.lexists(mod.user_target()):
        mod.remove(mod.user_target())
        print('mod 已移除，已经开着的会话重启后停用。')
    service.uninstall()


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')
    if sys.version_info < (3, 9):
        sys.exit('需要 Python 3.9 或更新版本')
    args = sys.argv[1:]
    if args in ([], ['--replace']):
        install(bool(args))
    elif len(args) == 2 and args[0] == 'away':
        away(args[1])
    else:
        todo = {'status': status, 'connect': show_page, 'password': set_password, 'reload': reload_sessions, 'reset': reset, 'uninstall': uninstall}
        todo[args[0]]() if len(args) == 1 and args[0] in todo else sys.exit(__doc__)


if __name__ == '__main__':
    main()
