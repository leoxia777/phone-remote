# 给 Claude 的安装说明

你（Claude）正在帮用户安装 phone-remote：让用户在手机浏览器里跟进这台电脑上的 Claude Code 会话。请按顺序做完，命令由你运行，只有标了“请用户”的地方才停下来，用一两句话说清楚要点哪里。

## 规则

- 开始前告诉用户会装什么、装在哪里，得到同意再动手：
  - 代码：`~/.phone-remote/app`
  - mod：`~/.claude/skills/phone-remote`，对所有项目生效，以用户权限运行，没有沙箱
  - 本地服务：登录电脑后自动启动，监听局域网端口 18787
- 不要替用户输入密码、登录账号，也不要替用户点系统授权。
- 不要读出或贴出 `~/.phone-remote/` 里的 `phone.key`、`mod.key`、`code`、`phone-link.txt`、`connect.html`，它们等同于密码。
- 不要把 18787 端口映射到公网，不要关闭系统防火墙。
- 某一步失败，先看报错再处理；不要跳过，也不要说装好了。

## 1. 检查环境

| 需要 | 检查 | 没有时 |
|---|---|---|
| Python 3.9+ | macOS `python3 --version`；Windows `py --version` | macOS 运行 `xcode-select --install`，请用户在弹窗点“安装”；Windows 运行 `winget install Python.Python.3.13` |
| Git | `git --version` | macOS 同上；Windows 运行 `winget install Git.Git` |
| Claude Code 2.1.358+ | 只用桌面 App：App 保持最新即可。用终端：`claude --version` | 终端版太旧时运行 `claude update` |

Linux 没有常驻脚本，请看 README 里的 Docker 部署。

终端版低于这个版本时，mod 会整个加载失败，不会有提示。

## 2. 下载并安装

macOS：

```bash
git clone https://github.com/leoxia777/phone-remote.git ~/.phone-remote/app
```

```bash
python3 ~/.phone-remote/app/install.py
```

Windows（PowerShell）：

```powershell
git clone https://github.com/leoxia777/phone-remote.git "$HOME\.phone-remote\app"
```

```powershell
py "$HOME\.phone-remote\app\install.py"
```

- 已经下载过，就在那个文件夹里 `git pull`，再运行一次 `install.py`。
- 提示“没有安装：下面的位置已经装过”时，把列出的位置告诉用户，同意后加 `--replace` 重新运行。
- 请用户：系统弹出防火墙提示时点“允许”；Windows 只勾“专用网络”。

## 3. 连接手机

安装程序会在电脑浏览器里打开连接页。请用户：

1. 手机和电脑连同一个 Wi-Fi，用**相机**扫二维码，在浏览器里打开。
2. 在浏览器的分享或菜单里点“添加到主屏幕”。
3. 把连接页上的**连接码**记到密码管理器。人在外面换手机时要用，那时看不到这一页。

连接页关掉了，用 `install.py connect` 再打开。

## 4. 外出时也能用（可选）

问用户要不要在外面用。不需要就跳过。

phone-remote 不绑定任何组网工具，只要手机能访问到电脑的 18787 端口就行。用户已经有组网工具，就直接用它。没有的话，按下表推荐：

| 手机 | 电脑 | 手机上装什么 |
|---|---|---|
| 安卓 | Tailscale | 官方安装包：https://pkgs.tailscale.com/stable/#android |
| iPhone，有非中国大陆区 Apple 账户 | Tailscale | App Store 里的 Tailscale |
| iPhone，只有中国大陆区账户 | 贝锐蒲公英、节点小宝等 | App Store 里的同一款。两边必须用同一种工具 |

电脑上装 Tailscale：macOS 运行 `brew install --cask tailscale-app`，没有 Homebrew 就从 https://tailscale.com/download 下载；Windows 运行 `winget install Tailscale.Tailscale`。请用户输入系统密码、允许网络扩展，并登录。

然后找到组网工具分给这台电脑的地址（Tailscale 用 `tailscale ip -4`，其他工具看它的界面），填进去：

```bash
python3 ~/.phone-remote/app/install.py away 100.64.0.5
```

连接页会多出一个“外出”二维码。请用户在手机上连好组网工具后扫它，并关掉 Wi-Fi 用流量试一次。

## 5. 检查并收尾

```bash
python3 ~/.phone-remote/app/install.py status
```

应该看到服务正在运行、列出会话总数，以及 mod 的安装位置。

最后告诉用户：**已经开着的会话要重启才会连上**。请用户在手头的任务都停下后，完全退出再打开 Claude App；终端里的会话退出后用 `claude --resume` 打开。你自己也运行在其中一个会话里，所以不要替用户退出。

再用两三句话说明怎么用：

- 电脑要开着、不能睡眠。
- 传文件：手机点“附件”；要电脑上的文件，就在会话里说“把某某文件发到我手机”。
- 换手机或链接失效：在手机浏览器打开原来的网址，输入连接码。
- 手机丢了：在电脑上运行 `install.py reset`，旧手机立刻失效。

## 卸载

```bash
python3 ~/.phone-remote/app/install.py uninstall
```

密钥和收发过的文件还在 `~/.phone-remote/`，是否删除请问用户。
