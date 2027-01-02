# SPDX-License-Identifier: AGPL-3.0-or-later
"""把本地服务装成登录后自动启动的后台服务（macOS / Windows）。

python3 server/service.py install     安装并启动；改了配置或挪了文件夹后再运行一次
python3 server/service.py status      看是否在运行
python3 server/service.py uninstall   停止并移除，密钥和配置会保留
"""
import glob, hashlib, json, os, plistlib, subprocess, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, 'server.py')
HOME = os.environ.get('PHONE_REMOTE_HOME') or os.path.join(os.path.expanduser('~'), '.phone-remote')
LOG = os.path.join(HOME, 'service.log')
LABEL = 'phone-remote'
STAMP = os.path.join(HOME, 'installed')  # 上次装的是哪一版，用来判断要不要重装
PLIST = os.path.expanduser(f'~/Library/LaunchAgents/{LABEL}.plist')


def mac_plist():
    return plistlib.dumps({
        'Label': LABEL,
        'ProgramArguments': [sys.executable, SERVER],
        'EnvironmentVariables': {'PHONE_REMOTE_HOME': HOME, **{
            k: os.environ[k] for k in ('CLAUDE_CONFIG_DIR',) if os.environ.get(k)}},
        'RunAtLoad': True,
        'KeepAlive': True,
        'StandardOutPath': LOG,
        'StandardErrorPath': LOG,
    })


def mac(action):
    domain = f'gui/{os.getuid()}'
    subprocess.run(['launchctl', 'bootout', f'{domain}/{LABEL}'], capture_output=True)
    if action == 'uninstall':
        if os.path.exists(PLIST):
            os.remove(PLIST)
        return
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    with open(PLIST, 'wb') as f:
        f.write(mac_plist())
    for _ in range(10):  # 旧的还没退干净时会报错，等一下再试
        got = subprocess.run(['launchctl', 'bootstrap', domain, PLIST], capture_output=True, text=True)
        if got.returncode == 0:
            return
        time.sleep(0.5)
    sys.exit(f'launchctl 没有装上：{got.stderr.strip()}')


def quote(text):
    return "'" + text.replace("'", "''") + "'"  # PowerShell 单引号字符串


def windows_script(action):
    stop = (f'Stop-ScheduledTask -TaskName {LABEL} -ErrorAction SilentlyContinue\n'
            f'Unregister-ScheduledTask -TaskName {LABEL} -Confirm:$false -ErrorAction SilentlyContinue\n')
    if action == 'uninstall':
        return stop
    pythonw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')  # 不弹黑窗口
    return f'''{stop}$ErrorActionPreference = 'Stop'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute {quote(pythonw)} -Argument {quote(f'"{SERVER}"')}
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName {LABEL} -Action $action -Trigger $trigger -Settings $settings | Out-Null
Start-ScheduledTask -TaskName {LABEL}
'''


def windows(action):
    got = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', windows_script(action)],
                         capture_output=True, text=True)
    if got.returncode:
        sys.exit(f'计划任务没有装上：{got.stderr.strip()}')


def port():
    try:
        with open(os.path.join(HOME, 'config.json')) as f:
            return int(json.load(f).get('port', 18787))
    except FileNotFoundError:
        return 18787


def is_up():
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port()}/', timeout=2) as got:
            return 'phone-remote' in got.headers.get('Server', '')
    except (OSError, urllib.error.URLError):
        return False


def ask(path):
    """用手机的密钥问本地服务。"""
    with open(os.path.join(HOME, 'phone.key')) as f:
        key = f.read().strip()
    request = urllib.request.Request(f'http://127.0.0.1:{port()}{path}', headers={'X-Key': key})
    with urllib.request.urlopen(request, timeout=10) as got:
        return json.load(got)


def sessions():
    """手机上能看到的会话。"""
    return ask('/sessions')


def runner():
    run = {'darwin': mac, 'win32': windows}.get(sys.platform)
    if not run:
        sys.exit('这个系统请用 Docker 部署，见 README')
    return run


def stamp():
    """服务启动时读的东西：代码、连接页模板、配置、用哪个 Python。index.html 每次打开都重新读，不算。"""
    paths = [p for p in sorted(glob.glob(os.path.join(HERE, '*.py'))) if not os.path.basename(p).startswith('test_')]
    found = hashlib.sha256(f'{sys.executable}\n{HERE}'.encode())
    for path in [*paths, os.path.join(HERE, 'connect.html'), os.path.join(HERE, 'base.css'), os.path.join(HOME, 'config.json')]:
        if os.path.exists(path):
            with open(path, 'rb') as f:
                found.update(f.read())
    return found.hexdigest()


def is_registered():
    """登录后会不会自动启动。光看端口不够，可能是手动运行的。"""
    if sys.platform == 'darwin':
        try:
            with open(PLIST, 'rb') as f:
                is_same = f.read() == mac_plist()
        except FileNotFoundError:
            return False
        return is_same and subprocess.run(['launchctl', 'print', f'gui/{os.getuid()}/{LABEL}'], capture_output=True).returncode == 0
    return subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                           f'Get-ScheduledTask -TaskName {LABEL} -ErrorAction Stop'], capture_output=True).returncode == 0


def is_current():
    try:
        with open(STAMP) as f:
            is_same = f.read() == stamp()
    except FileNotFoundError:
        return False
    return is_same and is_up() and is_registered()


def install(is_forced=False):
    """返回有没有改动；已经是最新的并且在运行就不动。"""
    run = runner()
    if not is_forced and is_current():
        print('本地服务已经是最新的，正在运行，没有重装。')
        return False
    os.makedirs(HOME, mode=0o700, exist_ok=True)
    os.chmod(HOME, 0o700)
    run('uninstall')
    time.sleep(1)
    if is_up():
        sys.exit(f'端口 {port()} 上已经有一个 phone-remote 在运行，先停掉它再安装')
    run('install')
    for _ in range(20):
        if is_up():
            with open(STAMP, 'w') as f:
                f.write(stamp())
            print('本地服务已装好并在运行，登录电脑后会自动启动。')
            return True
        time.sleep(0.5)
    sys.exit(f'服务装上了但没有启动成功，看看日志：{LOG}')


def uninstall():
    runner()('uninstall')
    if os.path.exists(STAMP):
        os.remove(STAMP)
    print(f'本地服务已移除。密钥、配置和收发的文件还在 {HOME}')


def status():
    if not is_up():
        return print('本地服务：没有运行')
    print(f"本地服务：正在运行，端口 {port()}{'' if is_current() else '（不是最新的，再运行一次安装）'}")


if __name__ == '__main__':
    todo = {'install': install, 'uninstall': uninstall, 'status': status}.get(' '.join(sys.argv[1:]))
    todo() if todo else sys.exit(__doc__)
