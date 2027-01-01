# 给 Claude 的安装说明

你（Claude）正在帮用户安装 phone-remote：让用户在手机浏览器里跟进这台电脑上的 Claude Code 会话。请按顺序做完，命令由你运行，只有标了“请用户”的地方才停下来，用一两句话说清楚要点哪里。

## 规则

- 开始前告诉用户会装什么、装在哪里，得到同意再动手：
  - 代码：`~/.phone-remote/app`
  - mod：`~/.claude/skills/phone-remote`，对所有项目生效，以用户权限运行，没有沙箱
  - 本地服务：登录电脑后自动启动，监听端口 18787
  - Tailscale：把手机和电脑连成一个加密的私有网络，两边都要装，登录同一个账号
- 不要替用户输入密码、登录账号，也不要替用户点系统授权。
- 不要读出或贴出 `~/.phone-remote/` 里的 `phone.key`、`mod.key`、`code`、`phone-link.txt`、`connect.html`，它们等同于密码。
- 不要把 18787 端口映射到公网，不要关闭系统防火墙。
- 某一步失败，先看报错再处理；不要跳过，也不要说装好了。

第 1 到 4 步在电脑上做，第 5 步在用户的手机上做。每次请用户操作时，都说清楚是在电脑上还是手机上。

## 1. 看已经装了什么

已经有的不要重装，只补缺的。先运行：

```bash
python3 ~/.phone-remote/app/install.py status
```

Windows 用 `py "$HOME\.phone-remote\app\install.py" status`。

- **提示没有这个文件**：多半没装过，从第 2 步开始。但如果 `~/.claude/skills/phone-remote` 已经存在，说明代码装在别的文件夹，先问用户在哪里，在那个文件夹里更新，不要再下载一份。
- **能运行**：把结果告诉用户。要更新就做第 4 步的“已经下载过”；服务、mod 都正常并且是最新的，直接跳到还没做的那一步，比如装 Tailscale 或连接手机。

## 2. 检查环境

版本够就用现有的，不要重装或升级。

| 需要 | 检查 | 没有时 |
|---|---|---|
| Python 3.9+ | macOS `python3 --version`；Windows `py --version` | macOS 运行 `xcode-select --install`，请用户在弹窗点“安装”；Windows 运行 `winget install Python.Python.3.13` |
| Git | `git --version` | macOS 同上；Windows 运行 `winget install Git.Git` |
| Claude Code 2.1.358+ | 只用桌面 App：App 保持最新即可。用终端：`claude --version` | 终端版太旧时运行 `claude update` |

Linux 没有常驻脚本，请看 README 里的 Docker 部署。

终端版低于这个版本时，mod 会整个加载失败，不会有提示。

## 3. 电脑：装 Tailscale

手机和电脑靠 Tailscale 连接，在哪里都用同一个地址，这一步不能跳过。

先看有没有装过：macOS 看 `/Applications/Tailscale.app` 或 `tailscale` 命令在不在，Windows 运行 `tailscale version`。已经有就不要再装，也不要换安装方式。运行 `tailscale status`，已经登录就做第 4 步。

- macOS：运行 `brew install --cask tailscale-app`，没有 Homebrew 就从 https://pkgs.tailscale.com/stable/#macos 下载 .pkg。找不到 `tailscale` 命令时，用完整路径 `/Applications/Tailscale.app/Contents/MacOS/Tailscale`。
- Windows：运行 `winget install Tailscale.Tailscale`，不行就从 https://pkgs.tailscale.com/stable/#windows 下载 .exe。
- `tailscale.com` 在有些网络下直连不到，不影响安装和使用。下载用 https://pkgs.tailscale.com/stable/ ，登录和管理设备用 https://login.tailscale.com/admin ，这两个通常能直连。不要为此改用户的代理设置；用户想看官网，告诉他们只让 `tailscale.com` 和 `www.tailscale.com` 两个域名走代理，其他 Tailscale 域名保持直连。

请用户输入系统密码、允许网络扩展和 VPN 配置，并登录。它只接管设备之间的流量，不改系统代理；提醒用户不要选 Exit Node（出口节点）。点登录没有反应时，退出再打开 Tailscale，或运行 `tailscale login`，把它给出的网址打开给用户。

## 4. 电脑：装 phone-remote

**已经下载过**，就更新它，不要重新下载：

```bash
git -C ~/.phone-remote/app pull --ff-only
```

再运行下面的 `install.py`。它会比对版本，已经是最新的 mod 和服务会跳过，密钥和连好的手机不受影响。

**没下载过**：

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

- 提示“没有安装：下面的位置已经装过”时，把列出的位置告诉用户，同意后加 `--replace` 重新运行。
- 请用户：系统弹出防火墙提示时点“允许”；Windows 只勾“专用网络”。
- 提示还没有填 Tailscale 地址是正常的，接着就填。

### 填上电脑的地址

`install.py status` 里已经有 Tailscale 地址，就不用再填。没有的话，用 `tailscale ip -4` 查到 `100.` 开头的地址，填进去：

```bash
python3 ~/.phone-remote/app/install.py away 100.64.0.5
```

电脑浏览器会打开连接页，上面有二维码和连接码，请用户先别关。关掉了，用 `install.py connect` 再打开。

## 5. 手机：连上电脑

手机已经连过并且还能用，就跳过。

### 在手机上装 Tailscale

先问用户手机是哪一种，只做符合的那一种。都要登录和电脑相同的 Tailscale 账号。

| 手机 | 怎么装 |
|---|---|
| iPhone，一直开着代理（不管账户是哪个地区） | 不装，用代理 App 内置的，见下面“手机要一直开代理” |
| 安卓 | 官方安装包：https://pkgs.tailscale.com/stable/#android |
| iPhone，Apple 账户不是中国大陆区 | 在 App Store 搜索 Tailscale |
| iPhone，Apple 账户是中国大陆区 | 中国大陆区没有上架，先换其他地区的账户下载，见下面 |

安卓同一时间只能开一个 VPN，连接电脑时要先关掉代理 App。

中国大陆区账户，请用户自己操作：

1. 打开“设置”，点最上面的姓名，进入“媒体与购买项目”，点“退出登录”。
2. 再点“媒体与购买项目”，登录其他国家或地区的 Apple 账户。
3. 在 App Store 下载 Tailscale。
4. 用同样的方法退出，换回中国大陆区账户。Tailscale 可以继续使用。

只切换“媒体与购买项目”，不要退出 iCloud。以后更新 Tailscale 时，需要再登录下载时用的账户。

### 扫码

请用户：

1. 确认手机上的 Tailscale 已经连接，用**相机**扫电脑连接页上的二维码，在浏览器里打开。
2. 在浏览器的分享或菜单里点“添加到主屏幕”。
3. 把连接页上的**连接码**记到密码管理器。人在外面换手机时要用，那时看不到这一页。
4. 关掉 Wi-Fi，用流量再打开一次，确认在外面也能用。

### 手机要一直开代理

只适用于 iPhone。它同一时间只能开一个 VPN，开了 Tailscale，代理就会断开。先问用户手机上用的是哪个代理 App，再让它自己连 Tailscale，不用装 Tailscale App。带截图的步骤：https://phone-remote.nexthubx.io/guide/proxy/

都做完后再扫码。不要把 Tailscale 选成上网用的节点或出口节点，其他流量照旧走代理。

#### Stash（3.6 或更高版本，已在 iPhone 上实测）

1. 把下面的内容存成 `phone-remote.stoverride`，请用户传到手机（Mac 可以用隔空投送），用 Stash 打开并导入。

   ```yaml
   name: 连回电脑
   desc: 通过 Tailscale 连回电脑
   proxies:
     - name: my-tailnet
       type: tailscale
       hostname: my-phone
   ```

2. 在覆写（Override）页面确认它已启用，然后重新启动 Stash。
3. 在代理列表里打开 `my-tailnet` 的菜单，进入 Tailscale 页面，点“开始认证”（Start Authentication），用和电脑相同的账号登录。

电脑的地址会自动走 Tailscale，不用另写规则。参考 [Stash 文档](https://stash.wiki/proxy-protocols/proxy-types#tailscale)。

#### Surge（iOS 5.21 或更高版本，按官方手册整理，没有实测）

1. 用的是托管配置（订阅）时不能直接改，先复制成一份本地配置。
2. 新增一个代理策略，类型选 Tailscale，在它的编辑页面里登录，用和电脑相同的账号。Surge 会自己写好配置，结果类似这样：

   ```ini
   [Proxy]
   My Tailnet = tailscale, section-name=my-tailnet

   [Tailscale my-tailnet]
   interactive-login = true
   ```

   只粘贴这段不会登录，必须在编辑页面里完成一次。

电脑的地址会自动走 Tailscale，不用另写规则。参考 [Surge 手册](https://manual.nssurge.com/policies/tailscale.html)。

#### Shadowrocket（2.2.89 或更高版本，按社区手册和用户反馈整理，没有实测）

1. 在“设置”里打开 Tailscale，启用它，用和电脑相同的账号登录；也可以填 Tailscale 管理后台生成的认证密钥。密钥等同于密码，请用户自己填，不要发到会话里。
2. 编辑正在用的配置，在“通用”的“TUN 旁路路由”里删掉 `100.64.0.0/10`。不删的话，能看到电脑但打不开页面。
3. 在规则最前面加一条。已有的 `100.64.0.0/10` 走 DIRECT 的规则要删掉：

   ```
   IP-CIDR,100.64.0.0/10,TAILSCALE,no-resolve
   ```

更新远程配置会把第 2、3 步的改动冲掉，要重新改一次。参考 [Shadowrocket 社区手册](https://github.com/LOWERTOP/Shadowrocket#tailscale)。

### 想用 HTTPS（可选）

默认的网址虽然是 `http`，但 Tailscale 已经全程加密，不做这一步也安全。做了可以去掉浏览器的“不安全”提示。不要用自签证书，手机要逐台手动信任。

先告诉用户：证书记录是公开的，别人能看到电脑名和网络名，但访问不了。用户同意后：

1. 请用户打开 https://login.tailscale.com/admin/dns ，在 HTTPS Certificates 一栏点 Enable HTTPS。
2. 运行 `tailscale serve status`。已经有别的内容在用，就停下来问用户；没有的话运行：

   ```bash
   tailscale serve --bg 18787
   ```

   只用 `serve`，不要用 `funnel`，它会把页面公开到整个互联网。
3. 上一步会给出一个 `https://` 开头的网址，填进去：

   ```bash
   python3 ~/.phone-remote/app/install.py away https://my-mac.example.ts.net
   ```

4. 请用户重新扫二维码。网址变了，主屏幕上的旧图标也要重新添加。

第一次打开要等一分钟左右申请证书，超时就再刷新一次。Shadowrocket 还要在规则最前面加一条 `DOMAIN-SUFFIX,ts.net,TAILSCALE`。

不想用了：运行 `tailscale serve --https=443 off`，再用 `install.py away` 填回 `100.` 开头的地址。

### 连得上但很慢

运行 `tailscale status`，手机那一行有 `relay` 表示没能直连，数据在绕道中转。可以依次试：手机用自己的流量，不接别人的热点；在路由器和光猫上打开 IPv6；请宽带运营商把光猫改成桥接。

## 6. 检查并收尾

```bash
python3 ~/.phone-remote/app/install.py status
```

应该看到服务正在运行、Tailscale 地址、会话总数，以及 mod 的安装位置，并且没有“不是最新的”。

最后告诉用户：**已经开着的会话要重启才会连上**。请用户在手头的任务都停下后，完全退出再打开 Claude App；终端里的会话退出后用 `claude --resume` 打开。你自己也运行在其中一个会话里，所以不要替用户退出。

再用两三句话说明怎么用：

- 电脑要开着、不能睡眠。
- 传文件：手机点输入框里的“+”；要电脑上的文件，就在会话里说“把某某文件发到我手机”。
- 换模型或强度：点输入框里的模型名。只有开着的 App 会话能换，只影响这个会话；App 里显示的不会跟着变。
- 换手机或链接失效：在手机浏览器打开原来的网址，输入连接码。
- 手机丢了：在电脑上运行 `install.py reset`，所有手机立刻失效，要重新扫码；再到 https://login.tailscale.com/admin/machines 移除丢失的手机。

## 卸载

```bash
python3 ~/.phone-remote/app/install.py uninstall
```

密钥和收发过的文件还在 `~/.phone-remote/`，是否删除请问用户。
