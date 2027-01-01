#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""一条命令装好 phone-remote。macOS 用 python3，Windows 用 py。

python3 install.py               安装或更新：装 mod、装本地服务、打开手机连接页；已经是最新的部分会跳过
python3 install.py status        检查每一步是否正常
python3 install.py connect       再次打开手机连接页
python3 install.py away 地址     填上这台电脑的 Tailscale 地址，手机靠它连接；填 off 去掉
                                 开了 HTTPS 就填完整网址，比如 https://my-mac.example.ts.net
python3 install.py reset         手机丢了或链接泄露：换掉密钥和连接码，所有手机要重新连
python3 install.py uninstall     移除 mod 和本地服务
"""
import json, os, re, shutil, sys, time, urllib.request, webbrowser

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'server'))
sys.dont_write_bytecode = True
import mod, service  # noqa: E402

PAGE = os.path.join(service.HOME, 'connect.html')
CONFIG = os.path.join(service.HOME, 'config.json')


def show_page():
    for _ in range(20):  # 服务启动后才会写这个文件
        if os.path.exists(PAGE):
            break
        time.sleep(0.25)
    else:
        sys.exit('还没有手机连接页，先运行安装')
    webbrowser.open('file:///' + PAGE.replace(os.sep, '/').lstrip('/'))
    print(f'手机连接页已在浏览器打开：{PAGE}')


def install(is_replace=False):
    is_mod_new = mod.install(None, is_replace)
    service.install()
    if config().get('awayHost'):
        show_page()
        print('还没连过手机的话，用手机扫页面上的二维码。')
    else:
        print('还没有填 Tailscale 地址。在电脑上装好 Tailscale 并登录，再运行 install.py away 地址，就会打开手机连接页。')
    if is_mod_new:
        print('还要退出再打开 Claude，让已经开着的会话也加载。')


def loaded():
    with open(os.path.join(service.HOME, 'phone.key')) as f:
        key = f.read().strip()
    ask = urllib.request.Request(f'http://127.0.0.1:{service.port()}/sessions', headers={'X-Key': key})
    with urllib.request.urlopen(ask, timeout=5) as got:
        return json.load(got)


def status():
    service.status()
    if service.is_up():
        rows = loaded()
        print(f"Tailscale 地址：{config().get('awayHost') or '没有填'}")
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
    data = config()
    data.pop('awayHost', None)
    if host != 'off':
        data['awayHost'] = host
    os.makedirs(service.HOME, mode=0o700, exist_ok=True)
    with open(CONFIG, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    service.install()
    show_page()


def reset():
    for name in ('phone.key', 'code'):
        path = os.path.join(service.HOME, name)
        if os.path.exists(path):
            os.remove(path)
    shutil.rmtree(os.path.join(service.HOME, 'files'), ignore_errors=True)  # 旧手机上还留着文件地址
    service.install(is_forced=True)
    show_page()
    print('旧的链接、连接码和已连上的手机都失效了，收发过的文件副本也已清空。')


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
        todo = {'status': status, 'connect': show_page, 'reset': reset, 'uninstall': uninstall}
        todo[args[0]]() if len(args) == 1 and args[0] in todo else sys.exit(__doc__)


if __name__ == '__main__':
    main()
