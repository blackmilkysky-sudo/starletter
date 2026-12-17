# 开发与反馈

反馈时只附能复现问题的合成样稿；请遮挡原文、公众号账号、密钥、私人路径、署名和导读摘录。勿附 `local/` 数据库。

1. 在工作区创建 Python 3.13 虚拟环境，安装 `requirements.txt`。
2. 离线回归：`python -B -m unittest discover -s tests -v`。测试不会打开公众号，不需要网络。
3. 若装有 Edge 和 Playwright，可另跑 `python -B tests\web_smoke.py` 和 `python -B tests\watch_smoke.py`。
4. 改动页面时同步 [UI 规范](docs/UI规范.md)；改变输入或输出协议时同步 [任务 Schema](job.schema.json) 和 [Agent 指南](docs/Agent接入.md)。Release 只打包白名单中的源文件。
5. 修复涉及访问规则或可疑内容处理的问题时，使用自造的测试输入，并保持账号、网络和发布权限边界。