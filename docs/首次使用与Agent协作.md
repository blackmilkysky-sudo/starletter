# 星笺：给第一次使用的人

**星笺是装在每个人自己 Windows 电脑上的工作台。** 别人下载同一份代码后，使用的是自己的面板、稿件和导出目录，不用连你的电脑、GitHub 账号、公众号或 Agent。

## 下载与启动

- **公开仓库**：从 GitHub 的 Release 下载对应版本的 ZIP；若只发了源码，用 `Code → Download ZIP` 或 Release 的 `Source code (zip)`。[GitHub 官方下载步骤](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)。
- **私有仓库**：下载者需要有该仓库访问权，且在自己的 GitHub 账号接受邀请。也可由你明确准许，单独把经过清理的源码包交给对方；不要把自己的项目工作目录连数据库一起打包。[GitHub 官方邀请说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository)。
- 这是 Windows 源码包，不是必须装一个新 EXE 的服务。需要 Python 3.13、浏览器和项目依赖。先解压到自己的文件夹，在有 `app.py`、`requirements.txt` 的根目录打开 PowerShell：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\start.cmd --check
.\启动星笺.cmd
```

如果没有 Python，先用 [Python 官方 Windows 说明](https://docs.python.org/3.13/using/windows.html)安装。`.venv` 只为该项目准备依赖；第一次安装下载依赖需要网络，不上传稿件。装好后，下次双击「启动星笺.cmd」即可。运行入口优先使用项目的 `.venv`，不必切换 PowerShell 执行策略。

**交给自己的 Agent 安装时，可用这句：**

> 在我指定的 Windows 文件夹解压星笺发布包。先检查 Python 3.13，只在项目目录创建 .venv 并安装 requirements.txt。运行 start.cmd --check，检查通过后再运行启动星笺.cmd。不注册常驻程序、不打开公网端口、不登录公众号、不发送我的稿件。

安装动作必须由这个人自己或其已授权**本机终端权限**的 Agent 完成；云端 Agent 没有本机权限时可以给步骤或做任务文件，不能替他在桌面弹窗。在 GitHub 下载源码和在 Windows 启动应用是分开的两步。

## 上传多篇，一次排版并导出

1. 在「排版」页的左栏拖入多份文件，或逐行填多个公开链接。稿件在队列排开，点每篇看预览和导入提示。
2. 按篇选风格，也可以调好一篇后按「应用到全部」。默认每篇以自己的当前样式输出。
3. 点靠近导入区的 **批量排版并导出 N 篇**。它会在面板显示当前正在处理的稿名，逐篇生成 HTML、TXT 及配图，最后列出成功、导入失败和未排版项。失败不会拦住其他稿件。默认路径是 `out/星笺-…/`，另有含错误原因和结果路径的 `manifest.json`。只想要单篇，用顶部「导出当前稿」。
4. 这一步不调用 Agent、不上传正文、不会打开公众号后台或发布。要交稿时手动复制排版并在公众号正文中粘贴；原文授权、图像与署名由人复核。导入网页或载入外图是另一个主动操作，需要读取所选公开网站。

## Agent 能怎么参与？

| 场景 | 现在如何工作 |
|---|---|
| Agent 安装并打开面板 | 桌面打开的是本机浏览器界面，连接本机 Python。`--gui` 返回进程启动信号；不代表 Agent 保持会话或已出成品。 |
| Agent 先准备文件，再由人可视化校对 | 把你授权的文件做成任务 JSON，例如 [双稿示例](../examples/job.json)。Agent 用 `.\start.cmd --gui --job ".\任务.json"` 打开已预填的界面。之后你可编辑、套版与导出。 |
| 仅由 Agent 做批量输出 | 用 `.\start.cmd --headless --job ".\任务.json" --out ".\本次交付"`，调用同一本机排版引擎，返回路径与逐稿结果。不需要打开面板。 |
| 在面板里明确请 Agent 写一篇导读 | 「导读与署名 → AI 生成 → 调用 Agent → 生成本机请求」。确认后把编号给有本机权限的 Agent；它按 `AGENTS.md` 用 `--reply` 写回，你审核后采用。另有需单独配置并授权的模型直连选项。 |
| 上传一堆稿，按钮自动让最初部署的 Agent 接手改稿 | 当前没有这种常驻 Agent 桥接，也不会自动把文件发给部署 Agent。按钮执行本机规则排版，不会代写导读或调整文章观点。 |

Codex、Antigravity、DeepSeek Harness 与 WorkBuddy 都是通过同样的 CLI、任务 JSON 或公开线索交接，而不是被面板自动连接。若之后要做“只把选中的稿件送到指定 Agent”的自动任务交接，应另设手动授权、清楚列出接收方与文件范围，再允许启动。