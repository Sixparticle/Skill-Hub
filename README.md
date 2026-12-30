# Skill Hub

Codex Cloud、Dots 云电脑和其他 Agent 共用的私有 Skills 仓库。

## Skills

| Skill | 用途 |
| --- | --- |
| [social-product-trend-research](skills/social-product-trend-research/SKILL.md) | 从公开帖子、视频和评论发现具体生活问题，核实讨论热度、共鸣与走势。当期选品研究和周报对主报告每个合格方向逐项核验 Amazon US。 |
| [video-product-trend-research](skills/video-product-trend-research/SKILL.md) | 从 TikTok、YouTube Shorts 和长视频发现近期热门与新兴实体商品，核对 TikTok Shop US 与 Amazon US 销量，分批交付图文目录供用户评阅。 |
| [product-engineering-sourcing](skills/product-engineering-sourcing/SKILL.md) | 从实体产品概念开展技术拆解、材料工艺选型、成本BOM、供应商调查、询价与样品验证规划，生成HTML及配套数据。 |
| [tiktok-shop-video-research](skills/tiktok-shop-video-research/SKILL.md) | 查找和复查 TikTok Shop 带货视频，跨来源核对挂车商品与卖家，分析店铺主营并生成 HTML 报告。 |
| [task-driven-product-definition](skills/task-driven-product-definition/SKILL.md) | 从产品、类目、需求或评论拆解用户任务与现有替代方案，绘制机会邻接地图或定义专用产品概念。 |

## 在云端使用

1. 让运行环境连接或克隆 `Sixparticle/Skill-Hub`，并将检出的仓库用作工作区。需要写回更新的环境应使用有写入权限的 GitHub 凭据。通过环境自带的 GitHub 授权或密钥设置管理凭据。
2. 使用工作区内的 `skills/`。如果 Agent 使用其他 Skills 目录，将所需 Skill 的整个文件夹复制到对应目录，保留其脚本和参考资料。
3. 实时社媒采样需要运行环境可用的 Treg 工具或 CLI。当期选品研究和周报必须执行 Amazon US 核验，可按核验步骤使用联网工具、卖家精灵和西柚洞察。离线热度脚本使用 Python 3 标准库。
