# SPDX-License-Identifier: AGPL-3.0-or-later
"""让安装前就开着的会话也加载 mod，不用退出 Claude App。

会话进程只在启动时加载 mod。结束空闲的进程，App 会在下次打开这个会话时重新启动它，历史都在；
App 自己也是这样回收闲置会话的。正在忙的等它做完再说，终端里的不动，结束了就真的退出了。
"""
import glob, json, os, signal, subprocess, sys, time

import mod, service

QUIET = 10           # 空闲满几秒才动手，免得正好接着做下一件事
GIVE_UP = 12 * 3600  # 一直没闲下来的，最多等多久
WATCHER = 'watcher=$!'  # Claude Code 自己用来监视 git 改动的子进程，不算在忙


def running():
    """Claude Code 自己记下的、正在运行的会话。"""
    found = {}
    for path in glob.glob(os.path.join(os.path.dirname(os.path.dirname(mod.user_target())), 'sessions', '*.json')):
        try:
            with open(path, encoding='utf-8') as f:
                row = json.load(f)
            found[int(row['pid'])] = row
        except (OSError, ValueError, KeyError, TypeError):
            pass  # 正在写，或者格式变了
    return found


def processes():
    """进程号 -> (父进程号, 启动时间, 命令)"""
    out = subprocess.run(['ps', '-axo', 'pid=,ppid=,lstart=,command='], capture_output=True, text=True,
                         env={**os.environ, 'TZ': 'UTC', 'LC_ALL': 'C'}).stdout
    rows = (line.split(None, 7) for line in out.splitlines())  # 启动时间占五段
    return {int(r[0]): (int(r[1]), ' '.join(r[2:7]), r[7] if len(r) > 7 else '') for r in rows}


def seconds(start):
    return time.mktime(time.strptime(start, '%a %b %d %H:%M:%S %Y'))


def is_same(row, now):
    """进程号会被重复使用，启动时间也要对得上。"""
    return row['pid'] in now and now[row['pid']][1] == ' '.join(str(row.get('procStart')).split())


def is_idle(row, now):
    if row.get('status') != 'idle' or time.time() - row.get('statusUpdatedAt', 0) / 1000 < QUIET:
        return False
    # 会话启动一分钟后才冒出来的子进程，是它放在后台跑的命令
    began = seconds(now[row['pid']][1])
    return not any(parent == row['pid'] and seconds(start) - began > 60 and WATCHER not in command
                   for parent, start, command in now.values())


def missing(source):
    """正在运行、但还没加载 mod 的会话。"""
    online = {r['id'] for r in service.sessions() if r['online']}
    now = processes()
    return {pid: row['procStart'] for pid, row in running().items()
            if (row.get('entrypoint') == 'claude-desktop') == (source == 'app') and row.get('kind') == 'interactive'
            and row.get('sessionId') not in online and is_same(row, now)}


def step(todo):
    """结束已经空闲的，返回还要接着等的。"""
    rows, now, left = running(), processes(), {}
    for pid, start in todo.items():
        row = rows.get(pid)
        if not row or row.get('procStart') != start or not is_same(row, now):
            continue  # 已经自己退出了
        if is_idle(row, now):
            os.kill(pid, signal.SIGTERM)
        else:
            left[pid] = start
    return left


def start():
    """交给独立的进程慢慢等：运行安装命令的那个会话，自己也要等这一轮说完才能重启。"""
    with open(os.path.join(service.HOME, 'reload.log'), 'w') as log:
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True)


def main():
    time.sleep(15)  # 服务可能刚重启，等已经有 mod 的会话连上来
    todo, end = missing('app'), time.time() + GIVE_UP
    while todo and time.time() < end:
        todo = step(todo)
        time.sleep(3)


if __name__ == '__main__':
    main()
