# 给 Claude 的安装说明

你（Claude）正在帮用户安装 phone-remote：让用户在手机浏览器里跟进这台电脑上的 Claude Code 会话。请按顺序做完，命令由你运行，只有标了“请用户”的地方才停下来，用一两句话说清楚要点哪里。

## 规则

- 开始前告诉用户会装什么、装在哪里，得到同意再动手：
  - 代码：`~/.phone-remote/app`
  - mod：`~/.claude/skills/phone-remote`，对所有项目生效，以用户权限运行，没有沙箱
  - 本地服务：登录电脑后自动启动，监听端口 18787
  - Tailscale：把手机和电脑连成一个加密的私有网络，两边都要装，登录同一个账号
- 能由你做的都由你做：下载、安装、填地址、重新加载会话。只有系统授权、登录账号和设置密码请用户亲自做。
- 不要替用户输入密码、登录账号，也不要替用户点系统授权。不要问用户密码；用户把密码发到了会话里，就提醒他换一个。
- 不要读出或贴出 `~/.phone-remote/` 里的 `phone.key`、`mod.key`、`setup.key`、`account.json`，它们等同于密码。
- 不要把 18787 端口映射到公网，不要关闭系统防火墙。
- 某一步失败，先看报错再处理；不要跳过，也不要说装好了。

第 1 到 5 步在电脑上做，第 6 步在用户的手机上做。每次请用户操作时，都说清楚是在电脑上还是手机上。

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

### macOS

1. 下载官方安装包，并核对签名。结果里要有 `Developer ID Installer: Tailscale Inc.`，没有就停下来：

   ```bash
   curl -fL -o ~/Library/Caches/Tailscale.pkg https://pkgs.tailscale.com/stable/Tailscale-latest-macos.pkg && pkgutil --check-signature ~/Library/Caches/Tailscale.pkg
   ```

2. 先告诉用户“电脑会弹出密码框，请输入开机密码”，再安装。密码由用户输入系统的密码框，不经过你：

   ```bash
   osascript -e "do shell script \"installer -pkg '$HOME/Library/Caches/Tailscale.pkg' -target /\" with administrator privileges"
   ```

   不行就运行 `open ~/Library/Caches/Tailscale.pkg`，请用户在安装器里一路点“继续”。不要用 Homebrew，它要在终端里输密码，你这里会卡住。
3. 运行 `open -a Tailscale`，请用户允许：
   - 网络扩展。macOS 15 或更高版本在“系统设置 → 通用 → 登录项与扩展 → 网络扩展”里打开 Tailscale；更早的版本在“系统设置 → 隐私与安全性”里点“允许”。
   - 弹窗询问是否添加 VPN 配置时，点“允许”。

找不到 `tailscale` 命令时，用完整路径 `/Applications/Tailscale.app/Contents/MacOS/Tailscale`。

### Windows

运行 `winget install Tailscale.Tailscale`，请用户在弹窗里点“是”。不行就从 https://pkgs.tailscale.com/stable/#windows 下载 .exe。装好后打开 Tailscale。

### 登录

请用户在 Tailscale 里点登录，在打开的网页里登录，没有账号就注册一个。提醒用户记住用的是哪个账号，手机上要登录同一个；不要选 Exit Node（出口节点），它会让所有上网流量绕道。

点登录没有反应时，退出再打开 Tailscale，或运行 `tailscale login`，把它给出的网址打开给用户。运行 `tailscale ip -4` 能看到 `100.` 开头的地址，就说明连上了。

`tailscale.com` 在有些网络下直连不到，不影响安装和使用：下载用 https://pkgs.tailscale.com/stable/ ，登录和管理设备用 https://login.tailscale.com/admin ，这两个通常能直连。不要为此改用户的代理设置；用户想看官网，告诉他们只让 `tailscale.com` 和 `www.tailscale.com` 两个域名走代理，其他 Tailscale 域名保持直连。

## 4. 电脑：装 phone-remote

**已经下载过**，就更新它，不要重新下载：

```bash
git -C ~/.phone-remote/app pull --ff-only
```

再运行下面的 `install.py`。它会比对版本，已经是最新的 mod 和服务会跳过，登录密码和连好的手机不受影响。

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
- 它会自己查这台电脑的 Tailscale 地址并填好。提示没有查到，就回到第 3 步，登录后再运行一次。查到的不对，用 `install.py away 地址` 改。

### 设置登录密码

第一次安装时，`install.py` 最后会在电脑的浏览器里打开一个设置页。请用户在那里设好账号和密码：账号默认是 `admin`，密码至少 8 位，以后在手机上用它登录。

保存后会自动进入管理页，“连接手机”下面是手机要打开的网址。请用户先别关。

- 页面失效，或者忘了密码：运行 `install.py password`，会重新打开一个；用户自己在登录页点“忘记密码”也一样。重设不需要旧密码，但所有手机都要重新登录，运行前先告诉用户。
- 关掉了页面，想再看手机要打开的网址：在电脑的浏览器打开管理页 `http://127.0.0.1:18787/manage`；不想登录就运行 `install.py connect`。

## 5. 电脑：检查

```bash
python3 ~/.phone-remote/app/install.py status
```

应该看到服务正在运行、Tailscale 地址、登录密码已设置、会话总数，以及 mod 的安装位置，并且没有“不是最新的”。

安装前就开着的会话，要重新加载才能从手机操作：

- macOS 桌面 App：不用你做，也不用退出 App。`install.py` 装好 mod 后，会在后台等每个会话空闲，再重启它的进程，历史都在，正在进行的任务不会中断。你所在的这个会话也一样，会在你说完话后重新加载，用户接着发消息就行。有漏掉的，运行 `install.py reload` 再来一次。
- Windows 桌面 App：请用户在任务都停下后，完全退出再打开。只关窗口不算退出。
- 终端：请用户退出会话，再用 `claude --resume` 打开。

## 6. 手机：连上电脑

手机已经连过并且还能用，就跳过。

### 在手机上装 Tailscale

先问用户手机是哪一种，只做符合的那一种。

| 手机 | 怎么装 |
|---|---|
| 一直开着代理（安卓和 iPhone 都一样，不管 Apple 账户是哪个地区） | 不装，用代理 App 内置的，见下面“手机要一直开代理” |
| 安卓，不需要一直开代理 | 官方安装包：https://pkgs.tailscale.com/stable/#android |
| iPhone，不需要一直开代理，Apple 账户不是中国大陆区 | 在 App Store 搜索 Tailscale |
| iPhone，不需要一直开代理，Apple 账户是中国大陆区 | 中国大陆区没有上架，先换其他地区的账户下载，见下面 |

中国大陆区账户，请用户自己操作：

1. 打开“设置”，点最上面的姓名，进入“媒体与购买项目”，点“退出登录”。
2. 再点“媒体与购买项目”，登录其他国家或地区的 Apple 账户。
3. 在 App Store 下载 Tailscale。
4. 用同样的方法退出，换回中国大陆区账户。Tailscale 可以继续使用。

只切换“媒体与购买项目”，不要退出 iCloud。以后更新 Tailscale 时，需要再登录下载时用的账户。

装好后，请用户在手机上打开 Tailscale（App 是英文的）：

1. 点 Get Started。
2. iPhone：询问是否添加 VPN 配置时点“允许”，输入锁屏密码，通知也点“允许”。安卓：点 Connect，允许建立 VPN 连接。
3. 点 Log in，登录和电脑**相同**的 Tailscale 账号。
4. 看到 Connected，并且设备列表里有这台电脑，就是连上了。

### 打开网址并登录

请用户：

1. 确认手机上的 Tailscale 已经连接，用浏览器打开电脑管理页上显示的网址，形如 `http://100.64.0.5:18787`。不想手动输入，可以用相机扫页面上的二维码，它只是网址，不含密码。
2. 输入账号和密码登录。让手机浏览器或密码管理器记住密码。
3. 在浏览器的分享或菜单里点“添加到主屏幕”，以后点图标就能进，不用再登录。
4. 关掉 Wi-Fi，用流量再打开一次，确认在外面也能用。

### 手机要一直开代理

安卓和 iPhone 同一时间都只能开一个 VPN，开了 Tailscale，代理就会断开。先问用户手机上用的是哪个代理 App，再让它自己连 Tailscale，不用装 Tailscale App。用的 App 不在下面时，请用户换成其中一款，或者连接电脑时临时关掉代理、改装 Tailscale App。给用户看的步骤：https://phone-remote.nexthubx.io/guide/proxy/

都做完后再打开网址登录。不要把 Tailscale 选成上网用的节点或出口节点，其他流量照旧走代理。

#### 安卓：FlClash（0.9.6 或更高版本，按发布说明和源码整理，没有实测）

1. 在 https://github.com/concord-net/FlClash/releases/latest 下载文件名带 `android-arm64` 的 .apk，安装并导入自己的订阅。
2. 在“工具”里进入 Tailscale，打开“启用 Tailscale”，其他保持默认。
3. 回到仪表盘启动 FlClash，出现“需要登录 Tailscale”时点“登录”，用和电脑相同的账号登录。
4. 看到“Tailscale 已连接”，并且设备里有这台电脑，就是连上了。

电脑的地址会自动走 Tailscale，不用另写规则。在“访问控制”里限制过应用的，要让手机浏览器也走 FlClash。放一段时间后打不开，停止再启动 FlClash，见 [issue 3429](https://github.com/concord-net/FlClash/issues/3429)。

#### 安卓：Clash Meta（CMFA，2.11.33 或更高版本，按源码和社区实测记录整理，没有实测）

它没有 Tailscale 开关，要改配置文件；用户不想改，就换成 FlClash。认证密钥和配置文件里的节点信息都等同于密码，请用户自己改，不要发到会话里。

1. 在 https://login.tailscale.com/admin/settings/keys 生成认证密钥。
2. 在“配置”里打开正在用的订阅的菜单，点“编辑”→“浏览文件”，导出 `配置文件.yaml`。
3. 在文件已有的 `proxies:` 和 `rules:` 下面，分别把这些内容加到最前面，地址换成 `tailscale ip -4` 查到的：

   ```yaml
   proxies:
     - name: my-tailnet
       type: tailscale
       hostname: my-phone
       auth-key: 换成你的认证密钥
       udp: true

   rules:
     - IP-CIDR,100.64.0.5/32,my-tailnet,no-resolve
   ```

4. 新建“文件”类型的配置，在“浏览文件”里导入改好的文件，保存并选中，保持规则模式。

手机上用 `http://100.` 开头的网址，不要用 HTTPS 网址。这份配置不会跟着订阅更新。参考[社区的实测记录](https://github.com/QianJinGuo/tailscale-clash-android)。

#### 安卓：v2rayNG

没有内置 Tailscale。请用户用 Clash 格式的订阅链接换成 FlClash，或者装 Tailscale App，连接电脑时再切换过去。

#### iPhone：Stash（3.6 或更高版本，已实测）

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

#### iPhone：Surge（iOS 5.21 或更高版本，按官方手册整理，没有实测）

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

#### iPhone：Shadowrocket（2.2.89 或更高版本，按社区手册和用户反馈整理，没有实测）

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

1. 请用户打开 https://login.tailscale.com/admin/dns ，用和电脑相同的账号登录。先看 MagicDNS 一栏，按钮是 Enable MagicDNS 就点一下；再在 HTTPS Certificates 一栏点 Enable HTTPS 并确认。按钮已经是 Disable 开头的，说明开着，不用动。带示意图的步骤：https://phone-remote.nexthubx.io/guide/#https
2. 运行 `tailscale serve status`。已经有别的内容在用，就停下来问用户；没有的话运行：

   ```bash
   tailscale serve --bg 18787
   ```

   只用 `serve`，不要用 `funnel`，它会把页面公开到整个互联网。
3. 网址会自动识别，不用填。运行 `install.py status`，“手机打开的网址”应该是 `https://` 开头的。用 Docker 运行的查不到，要把网址填到 `.env` 的 `PHONE_REMOTE_HOST=` 后面，再运行 `docker compose up -d`。
4. 管理页上的网址和二维码也会自动换成新的。原来 `100.` 开头的网址还能用；请用户在手机上打开新网址重新登录，并重新添加主屏幕图标。

第一次打开要等一分钟左右申请证书，超时就再刷新一次。Shadowrocket 还要在规则最前面加一条 `DOMAIN-SUFFIX,ts.net,TAILSCALE`。

不想用了：运行 `tailscale serve --https=443 off`，网址会自动换回 `100.` 开头的。用 Docker 运行的，要把 `.env` 里的地址改回来。

### 连得上但很慢

运行 `tailscale status`，手机那一行有 `relay` 表示没能直连，数据在绕道中转。可以依次试：手机用自己的流量，不接别人的热点；在路由器和光猫上打开 IPv6；请宽带运营商把光猫改成桥接。

## 7. 收尾

用两三句话告诉用户怎么用：

- 电脑要开着、不能睡眠。
- 传文件：手机点输入框里的“+”；要电脑上的文件，就在会话里说“把某某文件发到我手机”。
- 换模型或强度：点输入框里的模型名。只有开着的 App 会话能换，只影响这个会话；App 里显示的不会跟着变。
- 换手机：新手机连上 Tailscale，打开同一个网址登录。
- 改密码、看连接网址、让其他设备退出：在电脑上打开管理页 `http://127.0.0.1:18787/manage`，用同一个账号登录。
- 忘了密码：在登录页点“忘记密码”，电脑的浏览器会打开设置页。这要回到电脑上做，出远门前先把密码存好。
- 手机丢了：在电脑的管理页改密码，其他手机会立刻退出；要连收发过的文件副本一起清空，就运行 `install.py reset`。再到 https://login.tailscale.com/admin/machines 移除丢失的手机。

## 卸载

```bash
python3 ~/.phone-remote/app/install.py uninstall
```

密码、密钥和收发过的文件还在 `~/.phone-remote/`，是否删除请问用户。
