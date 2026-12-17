# 第三方依赖

本项目原创部分采用 AGPL-3.0-only，见 [COPYRIGHT.md](COPYRIGHT.md) 和 [LICENSE](LICENSE)。下列依赖各自的许可保持不变；发布源码包不附 Python 解释器或第三方 wheel。

本表用于发布前核对，不替代各组件的许可正文。Windows 验证环境的版本：

| 组件 | 用途 | 本机许可信息 | 分发方式 |
|---|---|---|---|
| [PyMuPDF 2.0](https://pymupdf.readthedocs.io/en/latest/about.html) / MuPDF | PDF 文本、图片提取 | GNU AGPL-3.0 或 Artifex 商业许可 | 由使用者安装；不包含 wheels 或二进制 |
| [python-docx 1.2.0](https://github.com/python-openxml/python-docx) | Word DOCX | MIT | 由使用者安装 |
| [lxml 6.1.3](https://lxml.de/) | python-docx 工具链 | BSD-3-Clause；附上游库声明 | 不打包 |
| [Beautiful Soup 4.15.0](https://www.crummy.com/software/BeautifulSoup/) / Soup Sieve 2.10 | 网页读取与选择器 | MIT | 由使用者安装 |
| [Pillow 13.0.0](https://github.com/python-pillow/Pillow) | 图片缩放及编码 | MIT-CMU；附上游库声明 | 由使用者安装 |
| [olefile 0.47](https://github.com/decalage2/olefile) | Word DOC 的 OLE 容器 | BSD-2-Clause（参见项目并入的许可） | `vendor/olefile-0.47.dist-info/LICENSE.txt`，随代码保留 |
| [typing_extensions 4.16.0](https://github.com/python/typing_extensions) | python-docx 的类型工具 | PSF-2.0 | 不打包 |
| [Playwright Python](https://github.com/microsoft/playwright-python) | 可选的 UI 自动化验证 | Apache-2.0 | 不作为运行时依赖，不包含浏览器 |

Playwright 的测试环境还使用 pyee 14.0.0（MIT）、greenlet 3.5.6（MIT AND PSF-2.0）及已安装的 Microsoft Edge；都不在源码分发包内。

星笺 UI 圆点、星轨与图标在仓库中以本地 CSS/SVG 定义。示范与测试稿为合成数据。NASA、国立天文台、ESO、Brave 与微信公众号仅为外部公共来源、可选服务或交付目标，不将其图文或服务标志随本包分发。