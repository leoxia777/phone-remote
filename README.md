# phone-remote

用手机浏览器跟进电脑上的 Claude Code 会话：看进度、发消息、批准操作、收发文件，回到电脑后在原来的会话里接着用。桌面 App 和终端都支持。

官网：https://phone-remote.nexthubx.io

个人项目，与 Anthropic 无关，也不是官方的 Remote Control。目前是早期版本，只在 macOS 上测试过。

## 安装

把这句话发给电脑上的 Claude Code，它会按 [INSTALL.md](INSTALL.md) 装好，只有系统授权、登录账号和设置密码要你亲自做，到时会停下来告诉你：

```text
按照 https://github.com/leoxia777/phone-remote/blob/main/INSTALL.md 的说明，帮我装好 phone-remote
```

想自己装，需要 Python 3.9+ 和 Claude Code 2.1.358+：

```bash
git clone https://github.com/leoxia777/phone-remote.git ~/.phone-remote/app
```

```bash
python3 ~/.phone-remote/app/install.py
```

Windows 把 `python3` 换成 `py`。自己装的话，先装好 Tailscale 并登录，再运行上面的命令。它会打开设置登录密码的页面，设好后自动进入管理页；再按下面的[连接手机](#连接手机)操作。

| 命令 | 作用 |
|---|---|
| `install.py` | 安装或更新 |
| `install.py status` | 检查服务、会话和 mod |
| `install.py connect` | 打开连接页，看手机要打开的网址 |
| `install.py password` | 设置或重设登录密码，重设后所有手机要重新登录 |
| `install.py reload` | 让安装前就开着的 App 会话也能用手机操作；安装时会自动做，只支持 macOS |
| `install.py away 地址` | 自动查到的 Tailscale 地址不对时，手动填 |
| `install.py reset` | 手机丢了：换掉密钥和密码，清空收发过的文件副本 |
| `install.py uninstall` | 移除 mod 和本地服务 |

只想让某个项目加载 mod：`python3 server/mod.py install --project 目录`，再运行 `python3 server/service.py install`。两种范围不能同时装，发现冲突会停下。注意列表里仍会显示所有会话的历史，只是其他项目不能实时跟进。

### Docker

用 Docker 代替常驻服务，不要两个一起用。Claude Code 和 mod 仍装在电脑上。

```bash
cp .env.example .env
```

按说明填好 `.env`，包括电脑的 Tailscale 地址，然后：

```bash
docker compose up -d --build
```

```bash
python3 server/mod.py install
```

```bash
python3 install.py password
```

连接页在 `~/.phone-remote/connect.html`。容器不能打开桌面 App，所以没开着的会话只能看、不能发消息；也读不到自建分组，因为分组存在 App 的设置文件里，那里可能有别的工具的密钥，没有挂进容器。要换端口，得同时改 `config.json`、`compose.yaml` 和 `Dockerfile` 里的健康检查。

## 会话

默认列出电脑上所有没归档的会话，脚本调用的（`claude -p`、SDK）除外；终端的只列最近 100 个。App 和终端的都有时分两个 tab。

- 层级和桌面 App 的侧栏一样：置顶、自建分组、项目，子会话收在上级会话下面。终端会话只按项目归类。手机上只能看，不能改。
- 没开着的 App 会话：可以看历史；发消息时电脑会自动打开它。30 秒内没送到，消息会撤回。
- 没开着的终端会话：只能看历史。
- 模型和强度：显示在输入框里。开着的 App 会话可以点它切换，只影响这个会话，不改默认值；App 里显示的不会跟着变，以手机为准。终端会话只能看，因为在终端里切换会连默认值一起改掉。
- 选单里的版本来自桌面 App 自带的 Claude Code：服务会用一份空配置短暂启动它来询问，不登录、不花额度。用过的旧型号在“更多模型”里。要额外额度的模型，被拒绝过一次后才会标出来；得先在电脑上选一次并同意。

## 文件

| 方向 | 怎么做 |
|---|---|
| 手机到电脑 | 在会话里点输入框的“+”。文件进入这个会话的临时文件夹，路径随消息发给 Claude |
| 电脑到手机 | 在会话里说“把某某文件发到我手机”。Claude 会按你的权限设置征求同意 |

- 单个文件最大 200 MB，副本 7 天后自动删除；要长期保留，请让 Claude 移到项目里。
- 手机不能浏览电脑上的文件夹。

## 连接手机

手机和电脑靠 [Tailscale](https://pkgs.tailscale.com/stable/) 连接，在哪里都用同一个地址。

1. 电脑：装上 Tailscale 并登录，设置好登录密码。
2. 手机：装上 Tailscale，登录和电脑相同的账号。每一步的详细说明见[文档](https://phone-remote.nexthubx.io/guide/#phone)。
3. 手机：用浏览器打开 `http://电脑的 Tailscale 地址:18787`，输入账号和密码。完整的网址和二维码在电脑的管理页上，设好密码后会自动打开。

`tailscale.com` 打不开时不影响使用：下载用 [pkgs.tailscale.com/stable](https://pkgs.tailscale.com/stable/)，管理设备用 [login.tailscale.com/admin](https://login.tailscale.com/admin/machines)，这两个通常能直连。

- iPhone 用的是中国大陆区账户：App Store 里没有 Tailscale，先换其他地区的账户下载，再换回来，做法见 [INSTALL.md](INSTALL.md#在手机上装-tailscale)。
- 手机要一直开代理：不要装 Tailscale App，改用代理 App 内置的。安卓用 FlClash 或 Clash Meta，iPhone 用 Stash、Surge 或 Shadowrocket，做法见 [INSTALL.md](INSTALL.md#手机要一直开代理)。
- 可以选择开启手机直接信任的 HTTPS 证书，在电脑上做，步骤见[文档](https://phone-remote.nexthubx.io/guide/#https)。

换手机时，在新手机上做第 2、3 步。

管理页在电脑上打开 `http://127.0.0.1:18787/manage`，手机上在平时的网址后面加 `/manage`，用同一个账号登录。可以看运行状态和连接网址、修改账号密码、让其他设备退出。

忘了密码，在登录页点“忘记密码”，电脑的浏览器会打开设置页；浏览器还登录着的话，也可以在管理页直接改。都不需要旧密码。用 Docker 或没有桌面时，在终端运行 `install.py password`。

## 安全须知

- 登录后能读所有会话、发消息、批准命令，请设一个别处没用过的密码。电脑上只存密码的哈希；连续输错 5 次，要等 5 分钟。手机丢了就在管理页改密码，其他手机会立刻退出；想连收发过的文件副本一起清空，运行 `install.py reset`。
- 能操作这台电脑，或者拿到已登录手机的人，都能改密码，所以电脑和手机都要有锁屏密码。
- 能打开登录页的人都能点“忘记密码”，但设置页只在电脑的桌面上打开，凭证不会发给对方；半小时内最多弹 3 次。
- 本地服务用的是 HTTP，由 Tailscale 负责加密。同一局域网里的设备也能访问到这个端口，要登录才能进，但那条路没有加密，所以只用 Tailscale 地址打开。**不要把端口直接暴露到公网。**
- mod 没有沙箱，以你的用户权限运行。
- 会话里的文件地址带有猜不到的编号，拿到完整地址的人不用登录也能下载，直到副本被删除。

## 配置

`~/.phone-remote/config.json`，可以没有这个文件：

| 字段 | 默认 | 说明 |
|---|---|---|
| `port` | `18787` | 本地服务的端口，改完要重启服务 |
| `awayHost` | 无 | 电脑的 Tailscale 地址，安装时自动填写，也可以用 `install.py away` 改。用 `tailscale serve` 开了 HTTPS 会自动识别，不用填；用别的方式配的 HTTPS，在这里填完整网址 |
| `asUser` | `false` | 设为 `true` 时，手机消息按你本人的话转达给 Claude，不再注明来自插件。权限确认不受影响 |

环境变量 `PHONE_REMOTE_HOME` 可以换掉 `~/.phone-remote` 这个位置，服务和 Claude Code 两边都要设。

## 目前的限制

- 电脑睡眠或关机后，手机上连不上
- 安装前就开着的会话，要重新加载才能从手机操作：macOS 的 App 会话会在空闲时自动重新加载，Windows 要退出再打开 App，终端要退出后用 `claude --resume` 打开
- Claude 提问或请你确认计划时，要回电脑处理
- 只有一个账号，所有手机看到的会话都一样
- 会话列表、分组和历史读的是 Claude 的本地文件，格式没有公开约定，Claude 更新后可能要跟着改
- Windows 和 Linux 没有在真机上测试过

## 开发

```bash
python3 server/test_server.py && python3 server/test_service.py && python3 server/test_mod.py
```

```bash
claude plugin test plugin
```

| 位置 | 内容 |
|---|---|
| `server/` | 本地服务和手机页面，只用 Python 标准库 |
| `plugin/` | Claude Code 里的 mod，负责上报会话、提交消息、收发文件和转发批准请求 |
| `docs/` | 官网，静态页面，不用构建 |

## 许可证

[AGPL-3.0-or-later](LICENSE)。你可以自由使用、修改，也可以商用。如果你把它或修改版发布给别人，或者把修改版做成网络服务给别人用，就必须以同样的许可证向这些人提供完整源代码。自己私下使用不需要公开。
