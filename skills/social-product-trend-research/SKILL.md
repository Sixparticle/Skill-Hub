---
name: social-product-trend-research
description: 从 TikTok、Reddit、YouTube 和 Facebook 的公开帖子、视频和评论中发现具体生活问题，发现范围不预设类目。核实独立亲历者、跨讨论串重复和评论共鸣，以可比样本判断近 28 天热度和近 7 天走势。用于社媒热点周报、行为证据与需求价值评审、选品线索、历史回测和采样预算测算。当期选品研究和周报每轮逐项核验主报告中合格方向的 Amazon US 供给、可购与可比销量；已查范围内找不到精准产品时，必须查找解决相邻需求的产品并调研其代表商品销量。
---

# 社媒需求发现与产品机会评审

**给谁做什么决定。** 每轮为选品负责人找出原先不知道的具体使用困难，判断下一笔研究资源花在哪里。本 Skill 最强的肯定结论是「值得优先进入产品专项研究」；打样、采购、利润测算、工程可行性和合规留给专项工作。本轮没有值得追的线索时，也要说明为什么、最大的疑点和下一步。

**不可跨的边界。** 全球社媒先行、不预设类目（原 Beauty & Personal Care 等四个大类不再享有默认优先级，其社区仅作补查参考，见[类目与补查入口表](references/category-entry-map.md)）；只研究整体尺寸较小的实体商品，归纳方向后按[小件准入与筛选记录](references/collection.md#小件准入与筛选记录)判断，成熟通用品的同形态开发直接排除（[评审阶段产品方向排除](references/screening-rules.md#评审阶段产品方向排除)）。社媒发现与 Amazon US 商业证据分开记录：先从原帖和评论归纳谁在什么场景做什么、卡在哪里，再用这个需求指导检索，不从类目或产品词起手。热门需求榜与严格的高价值机会榜相互独立，正式榜允许为空；单个 Agent 不得模拟独立评审票。单轮预算上限与预留机制不变，不把历史余额当作新授权。用户指定的类目、平台、地区、时间和预算优先。

**从哪里开始。** 每轮新建一个运行目录并全程复用。启动时读取已授权工具、剩余预算与配额、历史可用范围、时间窗和交付目录；无历史就限定新颖性范围，权限或预算不足就如实披露受限，只有缺失信息会改变范围或授权时才打断用户。时间窗默认广采近 30 天、热度近 28 天、走势近 7 天；TikTok 社媒采样使用公开内容。

**卡住时交付什么。** 已核、推翻、未决、受限的部分都要可追溯。无正式机会也可以交付：写出已发现的问题、依据、最大疑点、最低成本查法和停止条件；未完成项写明缺什么、为什么受限；限制某个商品方向时保留有启发性的用户事实及排除原因。

## 推进步骤

每次只处理当前一步，完成后按脚本提示继续。中断后用同一运行目录续跑：复用同一队列、回包和已提交判断，不重排计划、不重复计费；对结果未知的付费请求先查账或标受限，防止重复计费；材料版本变化时只复核受影响判断，旧引文与旧结果保留。

| 步骤 | 要做的事 | 细则 |
|---|---|---|
| 1 采集或读档 | 按「平台 × 日期段」建覆盖计划并广采四平台，或读取已归档运行；确认首批回包可定位、字段完整、费用对账一致 | [采集与覆盖](references/collection.md)、[分平台采样](references/platform-sampling.md) |
| 2 阅读与初读 | 按统一批次阅读，每条材料提交一行短判断；未提名写明原因并选原句；标题预览只用于决定是否展开 | [从素材到可复核的判断](references/reading-evidence.md) |
| 3 归并与展开 | 合并同义任务并做历史排重，按 H1–H4 四问展开（实际代价、剩余缺口、购买动机、净改善）：先判断困难，再判断买什么 | [需求价值评审](references/demand-value.md) |
| 4 查证与核验 | 先查最可能改变判断的一条事实，再复算问题热度；当期研究每轮逐项核验主报告合格方向的 Amazon US 供给，找不到精准产品时按相邻需求查到代表 ASIN 销量 | [问题热度](references/hotness.md)、[Amazon US 核验](references/amazon-us.md)、[多源需求验证](references/demand-evidence.md) |
| 5 交付 | 生成五层报告与研究卡，无正式机会也可交付；统计、链接、引用与最终状态相互矛盾时阻止正式交付 | [月报分层](references/report-layers.md)、[报告质量五项校验](references/report-quality.md)、[品类排除规则](references/screening-rules.md) |

## 不属于日常研究的任务

历史重筛、新旧策略 A/B 比较、扩量试验（3 万/5 万可初筛内容）与逐项验收清单只在用户明确要求比较方法或扩量时进行，见[冻结历史、盲审与离线复算](references/trials.md)与[扩量计划与入口分配](references/collection.md#扩量计划与入口分配)。日常研究不要求先选 A、B 或 discovery，也不要求预登记实验。

## 按任务读取

规则细节不进主文件，做到哪一步、需要哪条规则再读：

| 任务 | 读哪里 |
|---|---|
| 覆盖计划与模板、预算与预留、停采条件、可初筛口径、初筛抽查、评论归纳、离线复判 | [collection.md](references/collection.md) |
| 分平台入口与成本、评论抽取、扩量入口 | [platform-sampling.md](references/platform-sampling.md) |
| 批次与回执、续跑规则、证据角色、进入需求库 | [reading-evidence.md](references/reading-evidence.md) |
| 提名与证据、研究状态机、H1–H4 四问、市场核验记录与改判、记录对象与计数 | [demand-value.md](references/demand-value.md) |
| 热度标准与复算、历史口径复现 | [hotness.md](references/hotness.md)、[legacy-hotness.md](references/legacy-hotness.md) |
| 商品类型与用途核验、判定任务匹配、相邻需求核验 | [amazon-us.md](references/amazon-us.md)、[demand-evidence.md](references/demand-evidence.md) |
| 五层报告与首页入口、低产说明、研究卡与去向核对 | [report-layers.md](references/report-layers.md) |
| 中文语义校验、主表可读性、整包与季节性排除 | [report-quality.md](references/report-quality.md)、[screening-rules.md](references/screening-rules.md) |
| 归档索引与交付前排重、跨电脑共享 | [archive-history.md](references/archive-history.md)、[shared-history.md](references/shared-history.md) |
| 试验、回测、盲审与同预算对照、评审协议 | [trials.md](references/trials.md)、[review-protocol.md](references/review-protocol.md) |

脚本统一从 Skill 目录以相对路径运行（如 `python -B scripts/semantic_review.py`），用法见各参考文件。广采词起点见 [low-yield-queries.md](references/low-yield-queries.md)。
