# 前沿 Agent 文库

在电脑或手机上阅读 AI 公司博客，查找大模型和智能体方向的顶会论文。[打开文库](https://rundongmsft.github.io/agent-reader/) · [浏览论文](https://rundongmsft.github.io/agent-reader/#papers)

- 博客按来源、主题、标签和年份筛选，支持中英文正文搜索、双语阅读、目录和字号调整。可按 Hacker News 最高分讨论帖的积分或评论数排序。
- 论文按会议月份展示，可搜索中英文题名、作者、标签，查看双语摘要、会议原文和 PDF。引用次数来自匹配的 OpenAlex 记录，使用预印本数据时会标注。横线代表暂无匹配数据。
- 收藏、已读与阅读进度保存在当前浏览器。直接复制地址栏链接即可分享当前文章、论文或筛选结果。

## 数据更新

GitHub Actions 每天北京时间 07:17 计划运行一次，也可以在 Actions 页面手动运行。任务检查 OpenAI、Anthropic、Google AI、Microsoft Research 和通义千问的公开来源，优先使用官方中文，其余新增英文博客在运行器上用 Hy-MT3 翻译。提交数据后自动发布静态站点。[查看更新与部署记录](https://github.com/rundongmsft/agent-reader/actions/workflows/pages.yml)

论文来自 2025 和 2026 年的 ICLR、ICML、NeurIPS、ACL、EMNLP、NAACL、EACL、CVPR、AAAI、IJCAI 和 AAMAS。按题名和研究方向筛选，摘要来自会议论文集、Paper Copilot 或 OpenAlex。论文与引用数据按批次更新。机器翻译供辅助阅读，文章、配图和论文的署名及原始版本请见各条目的来源链接。

## 本地运行

在仓库根目录执行 `python -m http.server 8080 --directory site`，打开 `http://localhost:8080/`。

导入桌面版的双语论文库时，先用 `python -m pip install -r collector/requirements.txt` 安装依赖，再执行 `python collector/papers.py <papers.sqlite3 的路径>`。用 `python collector/verify.py` 校验索引与正文。`site/` 包含所有公开网页文件，推送到 `main` 后由 GitHub Pages 发布。
