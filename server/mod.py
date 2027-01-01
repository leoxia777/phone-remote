# SPDX-License-Identifier: AGPL-3.0-or-later
"""把 mod 装进 Claude Code。只复制文件夹，不需要 claude 命令。

python3 server/mod.py install                  所有项目都生效
python3 server/mod.py install --project 目录   只在这个项目生效
python3 server/mod.py status                   看装在了哪些地方
python3 server/mod.py uninstall [--project 目录]

两种范围不能同时装。发现冲突会停下并列出位置，加 --replace 才会先移除冲突的再安装。
"""
import argparse, json, os, shutil, sys

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'plugin')
NAME = 'phone-remote'
USER_HOME = os.path.expanduser('~')
SKIP = ('tests', 'types', '.DS_Store')  # 不装；types 是 Claude Code 加载后自己生成的


def user_target():
    root = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(USER_HOME, '.claude')
    return os.path.join(root, 'skills', NAME)


def project_target(folder):
    return os.path.join(os.path.realpath(folder), '.claude', 'skills', NAME)


def known_projects():
    """Claude Code 用过的项目文件夹，终端和桌面 App 的都在里面。"""
    root = os.environ.get('CLAUDE_CONFIG_DIR') or USER_HOME
    try:
        with open(os.path.join(root, '.claude.json'), encoding='utf-8') as f:
            return list(json.load(f).get('projects', {}))
    except FileNotFoundError:
        return []


def same(a, b):
    # 只比较所在文件夹：最后一段可能是指向源码的链接，不能跟过去
    return os.path.realpath(os.path.dirname(a)) == os.path.realpath(os.path.dirname(b))


def project_copies():
    found = {project_target(p) for p in known_projects()}
    return sorted(p for p in found if os.path.lexists(p) and not same(p, user_target()))


def contents(folder):
    found = {}
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in set(names) - set(SKIP):
            path = os.path.join(root, name)
            with open(path, 'rb') as f:
                found[os.path.relpath(path, folder)] = f.read()
    return found


def is_current(target):
    return os.path.isdir(target) and not os.path.islink(target) and contents(target) == contents(SOURCE)


def conflicts(project=None):
    if project is None:
        return project_copies()
    found = [user_target()] if os.path.lexists(user_target()) else []
    folder = os.path.dirname(os.path.realpath(project))
    while folder != os.path.dirname(folder):
        path = project_target(folder)
        if os.path.lexists(path) and not same(path, user_target()):
            found.append(path)
        folder = os.path.dirname(folder)
    return found


def remove(path):
    if os.path.islink(path):
        os.unlink(path)  # 只去掉链接，不动它指向的源码
        return
    if not os.path.exists(path):
        return
    try:
        with open(os.path.join(path, '.claude-plugin', 'plugin.json'), encoding='utf-8') as f:
            is_ours = json.load(f).get('name') == NAME
    except (OSError, ValueError):
        is_ours = False
    if not is_ours:
        sys.exit(f'{path} 不是 phone-remote 的 mod，没有动它，请自己看一下')
    shutil.rmtree(path)


def install(project, replace):
    """返回有没有改动；已经是最新的就不动。"""
    if project and not os.path.isdir(project):
        sys.exit(f'没有这个文件夹：{project}')
    target = project_target(project) if project else user_target()
    if project and same(target, user_target()):
        sys.exit('这是用户目录，要装到所有项目请去掉 --project')
    found = conflicts(project)
    if found and not replace:
        places = '\n'.join(f'  {p}' for p in found)
        sys.exit(f'没有安装：下面的位置已经装过，两边都装，同一个会话里可能重复加载。\n{places}\n'
                 '要移除它们再安装，请在命令后面加 --replace')
    for path in found:
        remove(path)
        print(f'已移除 {path}')
    if is_current(target):
        print(f'mod 已经是最新的，没有重装：{target}')
        return bool(found)
    remove(target)
    shutil.copytree(SOURCE, target, ignore=shutil.ignore_patterns(*SKIP))
    print(f"已装到 {target}\n{'只对这个项目' if project else '对所有项目'}生效。"
          '新开的会话会直接加载，已经开着的要重启才会加载。')
    if project:
        print('如果这个项目用 git，记得忽略 .claude/skills/phone-remote，免得提交进去。')
    return True


def status():
    everywhere, single = os.path.lexists(user_target()), project_copies()
    if everywhere:
        print(f"mod，所有项目：{user_target()}{'' if is_current(user_target()) else '（不是最新的）'}")
    for path in single:
        print(f"mod，单个项目：{path}{'' if is_current(path) else '（不是最新的）'}")
    if everywhere and single:
        sys.exit('有冲突：这些项目里的会话可能重复加载，请移除其中一边')
    if not everywhere and not single:
        print('mod：还没有安装')


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=['install', 'status', 'uninstall'])
    parser.add_argument('--project', metavar='目录')
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args()
    if args.action == 'install':
        install(args.project, args.replace)
    elif args.action == 'status':
        status()
    else:
        target = project_target(args.project) if args.project else user_target()
        if not os.path.lexists(target):
            sys.exit(f'这里没有安装：{target}')
        remove(target)
        print(f'已移除 {target}。已经开着的会话重启后才会停用。')


if __name__ == '__main__':
    main()
