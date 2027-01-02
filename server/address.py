# SPDX-License-Identifier: AGPL-3.0-or-later
"""手机要打开的网址。电脑上用 tailscale serve 开了 HTTPS，就自动用 https 网址。"""
import json, os, re, shutil, subprocess

PATHS = ('/Applications/Tailscale.app/Contents/MacOS/Tailscale', r'C:\Program Files\Tailscale\tailscale.exe')
MINE = re.compile(r'https://[^/:]+\.ts\.net(:\d+)?/?')  # tailscale serve 给的网址


def ask(*args):
    """运行 tailscale 命令；没装、没运行就是 None。"""
    for path in (shutil.which('tailscale'), *PATHS):
        if path and os.path.exists(path):
            try:
                got = subprocess.run([path, *args], capture_output=True, text=True, encoding='utf-8', timeout=3,
                                     env={**os.environ, 'TAILSCALE_BE_CLI': '1'},  # 在后台运行时，不要当成打开 App
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                continue
            if got.returncode == 0:
                return got.stdout


def ip():
    """这台电脑的 Tailscale 地址；没装、没登录就是 None。"""
    got = (ask('ip', '-4') or '').split()
    return got[0] if got and re.fullmatch(r'100(\.\d{1,3}){3}', got[0]) else None


def https(port):
    """tailscale serve 转发到这个端口的网址；没有开是空的，查不到是 None。"""
    try:
        sites = json.loads(ask('serve', 'status', '--json') or 'null')
        if sites is None:
            return None
        ours = [place for place, site in (sites.get('Web') or {}).items()
                if re.fullmatch(rf'http://(127\.0\.0\.1|localhost):{port}/?', site.get('Handlers', {}).get('/', {}).get('Proxy', ''))
                and sites.get('TCP', {}).get(place.rpartition(':')[2], {}).get('HTTPS')]
    except (ValueError, AttributeError):
        return None
    ours.sort(key=lambda place: not place.endswith(':443'))
    return 'https://' + ours[0].removesuffix(':443') if ours else ''


def urls(saved, port):
    """手机能打开的网址，第一个是首选。saved 是填过的地址，可以没有。"""
    plain = lambda place: place.rstrip('/') if place.startswith('https://') else f'http://{place}:{port}'
    if saved and saved.startswith('https://') and not MINE.fullmatch(saved):
        return [plain(saved)]  # 自己另外配的网址，不改
    found = https(port)
    if saved and saved.startswith('https://'):
        # 关掉 HTTPS 以后，填过的网址就打不开了
        saved = saved if found is None else ip() or (None if found else saved)
    got = [found] if found else []
    return got + ([plain(saved)] if saved else [])
