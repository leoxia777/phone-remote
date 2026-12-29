# phone-remote

用手机网页跟进电脑上正开着的 Claude Code 会话：看进度、发消息、批准或拒绝操作，回到电脑后在原来的会话里接着用。

个人项目，与 Anthropic 无关，也不是官方的 Remote Control。目前是早期版本，只在 macOS 上测试过。

## 能做什么

- 列出所有正开着、并且加载了 mod 的会话，显示状态和额度
- 查看最近的对话、实时回复和用过的工具
- 从手机发消息
- Claude 要弹窗确认时，在手机上同意或拒绝；没人回应就留给电脑上的弹窗

## 安装

需要 Python 3.9 或更新版本，以及支持 mod 的 Claude Code（2.1.287 起；开发时用的是 2.1.358）。

1. 启动本地服务，它会在 `~/.phone-remote/` 里生成密钥和手机链接：

   ```bash
   python3 server/server.py
   ```

2. 把 mod 装进 Claude Code。把下面的路径换成你下载这个仓库的位置，装好后新开的会话才会出现：

   ```bash
   claude plugin marketplace add /path/to/phone-remote
   ```

   ```bash
   claude plugin install phone-remote@phone-remote
   ```

3. 手机和电脑连同一个局域网，在手机上打开 `~/.phone-remote/phone-link.txt` 里的链接。

## 安全须知

- 拿到手机链接的人能读到所有已加载 mod 的会话，能发消息，也能批准命令。请像密码一样保管它。
- 目前是没有加密的 HTTP，只适合在可信的局域网里用。**不要把端口直接暴露到公网。**
- mod 没有沙箱，以你的用户权限运行。
- 要换掉泄露的链接：停掉服务，删除 `~/.phone-remote/phone.key`，再启动。

## 配置

`~/.phone-remote/config.json`，可以没有这个文件：

| 字段 | 默认 | 说明 |
|---|---|---|
| `port` | `18787` | 本地服务的端口，改完要重启服务 |
| `asUser` | `false` | 设为 `true` 时，手机消息按你本人的话转达给 Claude，不再注明来自插件。权限确认不受影响 |

环境变量 `PHONE_REMOTE_HOME` 可以换掉 `~/.phone-remote` 这个位置，服务和 Claude Code 两边都要设。

## 目前的限制

- 电脑睡眠、会话没开着，或者 mod 没加载时，手机上不能操作
- Claude 提问或请你确认计划时，要回电脑处理
- 不能传文件
- 所有手机共用一个链接，还不能按手机隔离会话
- Windows 和 Linux 没有测试过

## 开发

```bash
python3 server/test_server.py
```

```bash
claude plugin test plugin
```

| 位置 | 内容 |
|---|---|
| `server/` | 本地服务和手机页面，只用 Python 标准库 |
| `plugin/` | Claude Code 里的 mod，负责上报会话、提交消息和转发批准请求 |

## 许可证

[AGPL-3.0-or-later](LICENSE)。你可以自由使用、修改，也可以商用。如果你把它或修改版发布给别人，或者把修改版做成网络服务给别人用，就必须以同样的许可证向这些人提供完整源代码。自己私下使用不需要公开。
