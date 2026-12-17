# 第一次发布星笺到 GitHub

**我建议：用 GitHub Desktop，把干净源码先放进私有仓库检查。** 网上能否查看由你选。当前只准备了本地文件，**没有创建远程仓库、登录 GitHub、上传或公开**。

## 三条路线，选其一

| 方案 | 适合 | 怎么开始 |
|---|---|---|
| **A. GitHub Desktop（推荐）** | 第一次发布、还会继续更新 | 解压干净包，在桌面客户端把解压目录加入为本地仓库；审查文件、提交本地版本，再发布到私有仓库 |
| **B. GitHub 网页上传** | 不想装客户端，只想先传一次 | 网页新建私有仓库，上传解压后的源码文件和目录，不要只传一个 ZIP。上传后必查隐藏目录和工作流是否完整 |
| **C. Git 命令行** | 已有 Git，想要脚本化，或希望逐个命令核对 | 在干净目录初始化 Git，检查 staged 文件，再连接你自行创建的私有仓库并推送 |

## A · Desktop 一步一步

1. 解压 `release/Starletter-1.5.0-github-ready.zip` 到一个**新目录**。目录根应有 `README.md`、`LICENSE`、`app.py`。不要把平时使用的工作区、稿件文件夹或整个 E 盘一起加进仓库。
2. 打开 GitHub Desktop，用你自己的账号登录。选 **File → Add local repository**，选择刚才解压出的源码根目录。若客户端提示未初始化 Git，使用新建引导，在**这个目录**建立本地仓库；不要再生成模板 README、许可证或嵌套一层空仓库。
3. 在 **Changes** 核对文件。把说明填为 `Initial Starletter 1.5.0 release`，点击 **Commit**。此时只是把源代码存成一个本机版本，尚未上传。
4. 点击 **Publish repository**，输入仓库名，例如 `starletter-wechat-workflow`。**保留 Keep this code private**，核对发布到哪个账号，再确认。私有表示只有你及授权者可访问，但文件已上传到 GitHub。
5. 在网页确认 `README.md`、`LICENSE`、`.github/workflows/validate.yml` 都显示正确，Windows 检查通过，源文件无个人数据。确认要让别人看之前，不改公开。确定后才到仓库 **Settings → General → Danger Zone → Change repository visibility**。公开后别人可下载、分叉或复制，之后改回私有无法收回已经复制的文件。

[GitHub Desktop 的 Windows 官方步骤](https://docs.github.com/en/desktop/adding-and-cloning-repositories/adding-an-existing-project-to-github-using-github-desktop?platform=windows) · [仓库可见性官方说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)

## B · 完全用网页

1. 在 GitHub 新建空的私有仓库。授权已经在源码包中，勿另外勾选自动建 README、.gitignore 或别的许可证。
2. 在仓库文件页用 **Add file → Upload files**，拖入解压后的源码。浏览器上传有单文件大小上限（官方目前为 25 MiB），还可能漏掉以点开头的目录。确认 `.agents` 与 `.github` 目录及 `.gitignore` 都在；若只缺点号文件，可按[网页补传说明](GitHub网页补传.md)在仓库根目录手动建立准确路径；复制专用的非点号 TXT 内容。不要只为解决上传改名或删除项目的配置文件。
3. 填提交说明并确认，按 A 的步骤检查后再决定是否公开。[网页上传的官方步骤](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository)

## C · 命令行

以下仍只在**干净解压目录**运行。先自行创建空私有仓库，远端地址用你的仓库路径换掉占位符。先检查差异和 Git 作者邮箱，再推送；不需要把密码或令牌告诉任何人。

```powershell
git init -b main
git add --all
git diff --cached --stat
git diff --cached
git commit -m "Initial Starletter 1.5.0 release"
git remote add origin https://github.com/OWNER/REPOSITORY.git
git push -u origin main
```

[命令行官方步骤（Windows）](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github?platform=windows)

## 许可与公开前检查

- 源代码已选 **AGPL-3.0-only**，完整正文在 [LICENSE](../LICENSE)。当前 PDF 功能使用 [双重许可的 PyMuPDF 与 MuPDF](https://pymupdf.readthedocs.io/en/latest/about.html)。AGPL 保留现有 PDF 实现，允许使用、修改和按条款再分发。公开分发、以及提供改过的软件供他人远程交互时，应按许可证提供相应源码。自己的本机使用、个人稿件不会仅因用了星笺而变成开源素材。「请注明星笺」是署名请求，不附加许可义务。第三方许可见 [依赖说明](../THIRD_PARTY_NOTICES.md)。
- 源码包已经按明确清单筛选，不含本机数据库、缓存、成功以前的发布包、浏览器资料或真实稿件。公开前仍要人工核对 `Changes` / 仓库文件列表；不要提交 Git 凭据、浏览器导出、私人工作目录或截图。想隐藏提交邮箱，可先按 GitHub 的方式配置公开提交邮箱，再做第一次提交。
- 公开之后如需发正式版本，再建 `v1.5.0` GitHub Release。仓库是每天更新的源代码；Release 像带版本号的正式打包，不是第一次公开代码的必经步骤。建议等 Windows 合成检查通过再做。