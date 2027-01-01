---
name: phone-remote
description: 管理这台电脑上的 phone-remote（用手机远程控制 Claude Code 会话）。用户要打开手机连接页、设置或重设手机登录密码、手机丢了、填 Tailscale 地址、开启 HTTPS、查看状态、更新或卸载 phone-remote 时使用。
---

程序所在的文件夹写在 `~/.phone-remote/where` 里（只有一行路径），先读它。下面的 `install.py` 都指那个文件夹里的，macOS 用 `python3` 运行，Windows 用 `py`。

| 用户想做什么 | 运行 |
|---|---|
| 打开手机连接页 | `install.py connect` |
| 设置、修改或重设登录密码，忘了密码 | `install.py password` |
| 手机丢了 | `install.py reset`，再请用户到 https://login.tailscale.com/admin/machines 移除那部手机 |
| 填上电脑的 Tailscale 地址 | `install.py`，它会自己查；查不到再用 `install.py away 地址` |
| 会话在安装前就开着，手机上操作不了 | macOS 的 App 会话：`install.py reload`，空闲时自动重新加载。Windows 请用户完全退出 App 再打开；终端请用户退出后用 `claude --resume` 打开 |
| 查看状态 | `install.py status` |
| 更新 | 在那个文件夹里 `git pull --ff-only`，再运行 `install.py` |
| 卸载 | `install.py uninstall` |
| 开启 HTTPS，或手机连得上但很慢 | 看那个文件夹里的 `INSTALL.md` |

- 密码由用户自己在电脑浏览器打开的页面里输入。不要问用户密码，也不要让用户把密码发到会话里；用户发了，就提醒他换一个。
- 重设密码和 `reset` 会让所有手机退出，都要重新登录。`reset` 还会清空收发文件的副本。运行前先告诉用户。
- 不要读出或贴出 `~/.phone-remote/` 里的 `phone.key`、`mod.key`、`setup.key`、`account.json`。
