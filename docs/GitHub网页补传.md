# GitHub 网页补传点号文件

浏览器如果把点号文件或目录显示为 hidden，**不要重命名项目里的原文件**。解压的源码包仍保留原路径；可使用 GitHub 在网页创建文件的方式补齐。这里的步骤由你在有写入权限的仓库执行，星笺不会登录、上传或改动仓库。

1. 打开仓库 **Code** 页，回到根目录，确认正在改正确的分支。
2. 点 **Add file → Create new file**。
3. 在文件名栏输入下表的**目标路径**。输入 `/` 时 GitHub 网页会创建相应层级。粘贴右栏 TXT 的全部内容，**不带 Markdown 代码围栏**，不要把 TXT 的文件名当成 GitHub 目标文件名。
4. 先预览再提交。每个路径操作一次；如果已有同名文件，先比较差异，不要覆盖你原有的自定义设置。回到 Code 页点开目标文件核对。

| GitHub 目标路径 | 打开这个普通 TXT 复制内容 | 用途 |
|---|---|---|
| `.gitignore` | `01-gitignore-内容.txt` | 避免之后把缓存、稿件、数据库或密钥文件误提交 |
| `.github/workflows/validate.yml` | `02-validate工作流-内容.txt` | Windows 自动合成回归；不跑真实监测或发文 |
| `.agents/skills/wechat-forward/SKILL.md` | `03-Agent技能入口-内容.txt` | Codex 等可发现的项目级技能；如果本来已上传，无需再补 |

普通 TXT 镜像位于工作区 `release/GitHub网页补传/`，与对应源文件字节相同；不包含用户数据，也不需要把整个补传文件夹提交上去。若网页仍阻止工作流文件写入，请核对仓库写入权限和分支规则；优先改用 GitHub Desktop 或 Git，保留点号路径。

[GitHub 官方：在网页创建文件和子目录](https://docs.github.com/en/repositories/working-with-files/managing-files/creating-new-files)