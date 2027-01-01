# phone-remote

用手机浏览器跟进电脑上的 Claude Code 会话：看进度、发消息、批准操作、收发文件，回到电脑后在原来的会话里接着用。桌面 App 和终端都支持。

官网：https://phone-remote.nexthubx.io

个人项目，与 Anthropic 无关，也不是官方的 Remote Control。目前是早期版本，只在 macOS 上测试过。

## 安装

把这句话发给电脑上的 Claude Code，它会按 [INSTALL.md](INSTALL.md) 装好，需要你点允许、输密码或扫码时会停下来告诉你：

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

Windows 把 `python3` 换成 `py`。装完用手机扫电脑上打开的二维码，再退出并重新打开 Claude。

| 命令 | 作用 |
|---|---|
| `install.py` | 安装或更新 |
| `install.py status` | 检查服务、会话和 mod |
| `install.py connect` | 再次打开手机连接页 |
| `install.py away 地址` | 填上组网工具给电脑的地址，外出时用 |
| `install.py reset` | 换掉密钥和连接码，所有手机要重新连 |
| `install.py uninstall` | 移除 mod 和本地服务 |

只想让某个项目加载 mod：`python3 server/mod.py install --project 目录`，再运行 `python3 server/service.py install`。两种范围不能同时装，发现冲突会停下。注意列表里仍会显示所有会话的历史，只是其他项目不能实时跟进。

### Docker

用 Docker 代替常驻服务，不要两个一起用。Claude Code 和 mod 仍装在电脑上。

```bash
cp .env.example .env
```

按说明填好 `.env`，然后：

```bash
docker compose up -d --build
```

```bash
python3 server/mod.py install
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

## 外出和换手机

phone-remote 不绑定组网工具，手机能访问到电脑的 18787 端口就行，比如 Tailscale、ZeroTier、贝锐蒲公英。用 `install.py away` 填上地址，连接页就会多一个外出用的二维码。

手机要一直开代理时，不要另装 Tailscale，改用 Stash、Surge 或 Shadowrocket 内置的，做法见 [INSTALL.md](INSTALL.md#手机要一直开代理)。

用 Tailscale 时，可以选择开启手机直接信任的 HTTPS 证书，做法见 [INSTALL.md](INSTALL.md#想用-https可选)。

换手机或链接失效时，在浏览器打开 `http://电脑地址:18787`，输入连接码。连接码在连接页上，请提前记到密码管理器里。

## 安全须知

- 拿到手机链接或连接码的人，能读所有会话、发消息、批准命令。请像密码一样保管。手机丢了就运行 `install.py reset`。
- 用的是没有加密的 HTTP，只适合可信的局域网，或本身加密的组网工具。**不要把端口直接暴露到公网。**
- mod 没有沙箱，以你的用户权限运行。
- 会话里的文件地址带有猜不到的编号，拿到完整地址的人不用登录也能下载，直到副本被删除。

## 配置

`~/.phone-remote/config.json`，可以没有这个文件：

| 字段 | 默认 | 说明 |
|---|---|---|
| `port` | `18787` | 本地服务的端口，改完要重启服务 |
| `host` | 自动查找 | 写进手机链接的电脑地址，自动查到的不对时再填 |
| `awayHost` | 无 | 外出时用的电脑地址，或完整的 HTTPS 网址，由 `install.py away` 填写 |
| `asUser` | `false` | 设为 `true` 时，手机消息按你本人的话转达给 Claude，不再注明来自插件。权限确认不受影响 |

环境变量 `PHONE_REMOTE_HOME` 可以换掉 `~/.phone-remote` 这个位置，服务和 Claude Code 两边都要设。

## 目前的限制

- 电脑睡眠或关机后，手机上连不上
- 安装前就开着的会话，重启后才能从手机操作
- Claude 提问或请你确认计划时，要回电脑处理
- 所有手机共用一个密钥，看到的会话都一样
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
| `docs/` | 官网，一个静态页面 |

## 许可证

[AGPL-3.0-or-later](LICENSE)。你可以自由使用、修改，也可以商用。如果你把它或修改版发布给别人，或者把修改版做成网络服务给别人用，就必须以同样的许可证向这些人提供完整源代码。自己私下使用不需要公开。
