# 让四种 Agent 使用同一工作流

公众号查新优先推荐 [WorkBuddy](WorkBuddy查新指南.md)。在星笺「监测 → 网页搜索」默认选中，按需复制一次任务、本地定时或云端定时提示。星笺不安装或自启动 WorkBuddy，其他 Agent 路线和 JSON 格式不变。

以下是可直接交给各宿主的中文指令。它们依赖共同的能力：读取本项目和用户指定的素材、在**这台 Windows 电脑的交互会话**里运行 Python 命令。不是四种账号授权，不注入客户端，不更改任何全局配置。若宿主不能执行本机命令，请让它输出任务 JSON，保存后双击「启动星笺.cmd」打开工作台，或在 PowerShell 中运行 `py -3 app.py --gui --job "任务.json"`。JSON 任务不能直接拖进 GUI，`.starletter` 工作稿可以。

## Codex

> 打开 <星笺工作区>，按 AGENTS.md 使用星笺。把我选定的文件每份排成一篇，给每篇选适合的主题，打开本机窗口让我检查即可，不发布。

仓库提供 `.agents/skills/wechat-forward/SKILL.md`；不能发现技能时，直接读取 `AGENTS.md` 后执行相同 CLI。

## Antigravity

> 在本机 <星笺工作区> 读取 AGENTS.md。将我给的网页作为原稿，另给的公众号 HTML 仅作风格参考，保留来源，生成任务 JSON 并用 --gui --job 启动星笺。

## DeepSeek Harness

> 在本机 <星笺工作区> 按 AGENTS.md 和 job.schema.json 批处理我指定的稿件。用 --headless 导出，逐条检查 manifest.json，报告成功路径、缺图和失败原因。不要自动打开网页或发文。

## WorkBuddy

> 请在 <星笺工作区> 按 AGENTS.md 打开星笺，导入我选定的材料，设置正文 16、标题 24，作者和审核人只使用我给出的姓名，保留配图署名。

## 让当前 Agent 返回导读

在「导读与署名 → AI 生成 → 调用 Agent → 生成本机请求」确认后保持弹窗打开，把下面这句中的编号替换为界面中的任务号。再次处理只会写回这份请求。

> 按 <星笺工作区>\AGENTS.md，仅读取我的导读请求【编号】，依据原文写导读，并通过 --reply 写回。

## 参数与交付

```powershell
Set-Location -LiteralPath '<星笺工作区>'
py -3 app.py --check
py -3 app.py --gui --job '.\examples\job.json'
# 如果只要文件而不要窗口：
py -3 app.py --headless --job '.\examples\job.json' --out '.\out'
```

- `--gui` 立即返回 JSON，含 `pid` 与输入数量。默认目录为 `out`；若要跟踪某次交互导出，可指定专属 `--out`，待用户点导出后在其下按批次查看 `manifest.json`。`--serve` 前台启动并输出带临时令牌的本机入口，不要转发该地址。
- `--headless` 一篇一目录，标准输出为 JSON，`results[].file` 与 `results[].text` 是成品绝对路径。`warnings` 是建议人工核对的项目。个别失败保留其余成品，失败项有 `error`。`--open-wechat` 仅在本模式下全部导出成功后打开固定后台首页。
- `--prepare` 生成 `briefs.json` 和清单，不生成 HTML，不调用模型。每篇仅取标题和最多 12,000 字正文，图片标记移除，含正文中的链接文字。`--reply` 不覆盖已有回写。
- 进程退出码：0 已完成本次命令，1 启动或参数文件等全局错误，2 部分转换失败或命令行用法错误。检查 JSON 或 stderr，不能依赖状态码区分具体失败。交互窗口本身不包含登录凭据。
- 允许 Agent 直接调用 Python 或执行 `.\start.cmd`，如使用 PowerShell 处理中文输出，可先设 `[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)`。优先用数组传参；含特殊符号的 URL、正文更适合写进 UTF-8 JSON。不要用求值命令拼接文本。

## 协助监测

让 Agent 以 JSON 字符串数组提供关键词候选，每个词尽量有明确含义，例如 `["日食纪年","eclipse chronology","日食記録"]`，而不是「天文」这种宽泛词。运行 `py -3 app.py --watch-suggest ".\本批建议.json"` 只把建议加入待审。需要人工在「待审建议」勾选采纳，不会增加定时监测范围。

`--watch-status` 查看本机监测状态；`--watch-run` 按已经保存的设置执行一轮。不要仅因 Agent 认为有帮助就开启远端搜索或增加正文允许域名。

## 将你的公开网页检索导回星笺

在「监测 → 网页搜索」选择范围，点「复制给 Agent」。在你获授权使用的公开搜索中核对候选，严格按 [结果 Schema](search-results.schema.json) 回传对象。例子见 [虚构结果](../examples/search-results.json)。界面「导入结果」可粘贴，也可命令行 `py -3 app.py --watch-add-results "公开结果.json"`。星笺只保留与当前日期和篇数规则相符的线索，不自动发文。不具备联网能力的宿主应明确说明，不能把回忆、索引日期或搜索跳转网址冒充已验证的原文信息。

## 安装者、面板与执行者分开

Agent 可用本机终端安装项目并运行入口，或用 `--gui --job` 预填队列给人可视化处理。面板连接本机 Python，执行「批量排版并导出」时并不回连 Agent。界面里主动生成导读请求后，持该编号且有本地权限的 Agent 才能执行 `--reply` 回填，不要声称已经绑定或会自动接手。分享给别人用时按 [首次使用与 Agent 协作](首次使用与Agent协作.md) 解释。