# 需求价值评审与独立双榜

当期采集、离线新评和报告导出使用 `review.json` 顶层 `"value_protocol":"value-v1"`。先按[评审协议](review-protocol.md)判断需求是否发生、小件能否介入，锁定原票后再看市场资料。旧档原判和新评分别保存。脚本只核对记录与引用，评审人负责证据含义、同源和实际查证。

## 提名与证据

先执行 [trials.md](trials.md) 的快照步骤。保留原始请求及样本。固定对照与定向材料见 `supplemental.jsonl`，不得加入广采分母。每个问题及形态沿用稳定 ID。场景、任务、障碍相同但完成条件不同，用 `constraint_key` 明示关键差异。复用旧问题编号在前，首次发现及补强入口记入 `sources[]`，研究方法记入 `methods[]`。相同证据和形态复用各自 ID。

- 每条证据填 `evidence_id`、`platform`、样本 `id`、`type`、`role`。文字类型为 text、comment、caption、speech、subtitle，必须给出可在快照连续找到的 `quote`，另留原链接、中文 summary 和 semantic.status（checked、corrected 或 pending）。缺少语义复核不进入高价值榜。口述和字幕须将可复核原文存入对应样本，并标时间段。作者、时间和原文以快照为准。评论可提名，正式推荐需支持同一障碍的原帖或原创视频。
- 可见动作类型为 visual。原样本须有视频版本 `video_version`、秒数 `duration_s`、`frames_available:true`、可复看链接、作者和日期。冻结后查 `visual.jsonl`，证据填相同版本、`start_s`、`end_s`、`action`、`outcome`、`continuity`、`reviewer` 和 `reviewed:true`。无可复看画面不得填已复核。禁止用观察描述拼造引句。区分必要动作、剪辑与实际失败，画面不证明情绪或购买意愿。纯画面提名单报，不进入现行文字计数、当期对照和亲历人数。
- `inference` 和 `hypothesis` 记录关联事实、其他解释和推翻条件，只生成查证任务。视频、字幕和同作者的解释不重复计算人数。查证有困难记未知。只用当期审核通过的文字亲历记录生成热度输入。
- 合并在评审前完成，复核 `merged-review.json` 中的证据、反证、形态、别名和 `merge_conflicts`。有分歧时查看原记录，重新裁决后另存一份统一的评审输入，不拼票。不同形态不得借用彼此的验证结果。合并后热度证据按统一 `heat_key` 重新去重、复算。

## 记录对象与计数规则

| 记录对象 | 唯一含义 | 关键关系和约束 |
|---|---|---|
| 素材与证据 | 某一版本的原帖、视频或评论及其中可定位的表述 | 保留平台 ID、规范链接、作者、根帖、时间、版本、来源与短引。同一事实的转载不能增加人数 |
| 需求 | 某类人在具体场景完成一项任务时遇到的障碍 | 沿用 problem_id。完成条件实质不同可拆分，换商品名不新增需求。允许同帖多任务 |
| 解决路径 | 在哪一步做什么改变、希望出现什么可观察结果 | 允许无商品、流程调整、已有替代、DIY 或待研究小件。注明用户已试、他人建议或研究者假设 |
| 商品形态 | 用户最终购买和收到的具体物品 | 沿用 form_id 与 problem_id 共同核验。一个需求允许零个或多个形态，多个需求可引用同一商品，证据适用性各判 |
| 决策 | 当前推荐做什么及其证据边界 | 保存初判、复核、改判、反证、责任环节、下一步及停止条件。报告是这些记录的视图 |

各阶段保存自己的结论，后面的否决不抹掉前面的发现。计数同时展示：独立需求数、其中有介入路径的需求数、不同形态数、核实通过的形态数。按作者、原帖、材料、形态和需求得出的数字不互相代替；不同层发生重叠时标明包含关系，不求和。历史候选逐项给出旧 ID 的去向（拆分、合并或撤销），新材料先按材料登记，再做同义归并和历史排重。

## 研究状态机

优先投入能改变判断的查证。先看失败后果或反复负担，再看是否有明确的介入步骤、是否存在廉价反证、能否用一次查询排除重大误解。保留少量证据较少但条件非常具体的探索项目，避免全部资源被高互动或熟悉品类占用。按决策价值写出理由，不以加权总分抵消缺失证据。

| 状态 | 允许得出的结论 | 进入下一步的条件 |
|---|---|---|
| 有需求线索 | 用户描述过某件事，可能值得找上下文 | 还原任务与障碍，核实作者、版本和来源 |
| 有介入假设 | 可以说明在第几步改变什么 | 能列出已有办法、预期改善与反例，判断是否在商品范围内 |
| 值得优先补证 | 一次具体查证可能改变是否继续投入 | 写出缺口、最低成本查法、通过或停止条件 |
| 正式优先研究 | 该形态满足现有高价值协议，值得进入专项研究 | 严格双票、范围、H1 至 H4、美国场景、商业证据和交付质量全部通过 |
| 暂不推进 | 该路径已被反证、超出范围或预期净收益不足 | 说明适用边界和何种新证据足以重开，保留原问题 |

状态记录在需求的 `research_status` 字段，只用于解释行动；保留原生 needs、scope、opportunity_status、market_status 分项字段，状态档位不替代它们。单评审可以提出补证建议，不能计为正式核实。有分歧时独立第三方裁决，没有独立票就公开限制。

## 解决路径与需求展开

先逐条回答谁、何时何地、想做什么、在哪一步卡住、做过什么、结果如何、还剩什么问题。原话没有的信息留空。至少能定位任务和障碍才进入需求浏览层；只有商品名、模糊情绪或场景猜测的材料进入待补原文清单。单条具体经历可展示并标单源。疑问、建议、他人转述、实际尝试和解决后的经验分别记录。

每个合并后的需求都按三问展开，回答记入解决路径与形态假设：

- 现有办法为什么有效或失效，什么约束不能改变？
- 哪个操作步骤可能被简化、避免、保护、连接或更换？能否仅靠技巧或调整解决？
- 如果涉及实物，用户最终收到什么，怎样判断改善，新增什么负担？

展开输出记入 `expansion_status`：**有可解释路径**（能写清在哪一步做什么改变、可观察结果）、**缺关键信息**（列入待补原文清单）、**已有办法满足**（现成方案已覆盖任务）、**范围外**（按边界规则排除并保留原因）、**暂未找到可行介入点**（保留需求继续观察）。没有商品名也必须给出展开理由。

解决路径注明来源：用户已试、他人建议或研究者假设。关键词规则只提示可能路径，禁止首个匹配即决定形态。高代价、真实买后失败、多个独立亲历者、已有市场搜索却无形态的项目优先二次复看，另抽审普通未展开问题。禁止为了展示数量强制一题多解。

## 逐项判断

记录当前做法、发生频率、额外步骤、耗时、失败后果和放弃成本。区分一次性投入与持续负担。只有同一条件下频率和单次耗时都有依据时才估计累计成本。

| 位置 | 问题与需要主动寻找的反例 |
|---|---|
| 问题的 H1 | 是具体发生的返工、损耗、放弃、时间负担，还是将来可能发生的担心？单次高损与反复小损分别写。记录原文已有频率、金额或步骤，没说就留空 |
| 形态的 H2 | 同条件下最简单的技巧、现成品或 DIY 是否已足够？困难发生在安装、使用、清理还是收纳？先找一个最强成功反例；同条件足够就停该形态 |
| 形态的 H3 | 谁用、谁付、已经为什么付过钱、为什么会再单独买这件东西？付款人与购买对象分开。买过整机、内容、服务、配件、为拟议形态明确愿付分别归类；DIY、销量、同障碍好评都不能单独证明动机 |
| 形态的 H4 | 小件在哪一步起作用，能节省什么，又会增加哪些负担？比较现有做法和假设方案的完整过程，列可观察指标及最可能抵消收益的代价；效果未经试验只写假设 |

各项独立填 status（supported、mixed、pending、insufficient）、support 和 against（证据 ID 数组）、reason、scope、next_check。H4 另填 baseline（当前做法）、benefit（预期收益）、burden（安装清洁收纳等新增负担）、test（可观察验证方法）。支持结论须有可追溯支持，H1 至少引用一条有效使用证据。H2–H4 还可引用本形态已核记录的 source_ref 或 market_ref。存在反证仍判支持时填写 resolution 解释适用边界。反证足以否决时记录 veto 和依据，将形态置为暂不推进。问题真实不代表 H1 必然通过。

以下为合成片段，省略原有评审字段。用户报告已有办法奏效时，可以确认问题发生，同时否决新品缺口。

```json
{
  "need_status": "confirmed",
  "evidence": [{"evidence_id":"e1","platform":"Reddit","id":"post1","type":"text","role":"firsthand","same_task":true,"semantic":{"status":"checked"},"summary":"门扣每天卡住，调螺丝后恢复","quote":"The latch jammed daily. Adjusting the screw fixed it."}],
  "H1": {"status":"supported","support":["e1"],"against":[],"reason":"每日卡住","scope":"该作者使用条件","next_check":"查其他同款经历"},
  "forms": [{"id":"f1","form":"替换扣","opportunity_status":"暂不推进",
    "H2":{"status":"insufficient","support":[],"against":["e1"],"veto":true,"reason":"调整螺丝后恢复","scope":"该案例","next_check":"查调整后仍失败的实例"}}]
}
```

## 市场核验与导出

1. 每个形态填 `scope`（eligible、pending、excluded）、作用步骤 `solves_obstacle`、依据 `fit_evidence`、适配限制和 `fit_verified`。范围外形态暂不推进，保留真实需求。先核对美国场景的尺寸、安装、可得替代和任务条件。形态的 `us_fit` 填 status（direct、transferable、pending、low）、basis 和 ref。ref 引用已核证据，英文或观看地区不足以推断所在地。
2. 执行 [Amazon US 核验](amazon-us.md)和[多源需求验证](demand-evidence.md)。应核形态填 `market_due:true`。仅完成商品匹配、可购核实、可比销量及三项查证后填 `market_status:"verified"`、`match_verified:true`、`search_scope`、`market_ref`、`representative_asin`、布尔值 `purchaseable`、`sales_units` 和带周期与父子体的 `sales_basis`。相邻路径另填 `exact_gap`、`adjacent_scope`，销量仅归相邻品。三项查证均需 checked、范围和带 source_ref 的 records；实际查证无命中时，在对应 check 中填 empty_reason 和回包 source_ref。受限、缺销量、未查均留待验证，不能填零平账。
3. 运行 `python -B scripts/demand_catalog.py --snapshot-dir snapshot --review review.json --output-dir catalog`。有当期已核亲历包时加 `--heat-evidence evidence.json`，分组重筛必加 `--reads reads.jsonl`。用同一更新后输入执行 [报告校验](report-quality.md)。未查热度保持 pending。
4. `hot-needs.csv` 按问题收录原算法的 hot、very_hot，原始分平台数据见 product-evidence.json。高价值榜 `high-value.csv` 按形态收录已明确提名优先研究、原审通过、范围和作用合格、H1–H4 有支持、美国有直接或迁移依据、商业核验及质量复核通过的项目。热度不作为机会门槛。按证据完整性和下一步验证价值安排提名顺序。榜单可为空。
5. 同看 boards.html、needs.csv、opportunities.csv、pending-forms.csv、excluded-forms.csv、missing-evidence.csv 和质量问题。value_gaps 列未通过项。confirmed_needs、scope_verified_forms、market_checked、high_value_forms、in_report_opportunities 分别表示真实性、范围评审、完整市场核验、机会通过和正式交付。verified_opportunities 仅统计高价值形态。旧档不含新评审时保留原档位，缺项待核，不反推通过。未完成盲审或未对账不能宣称同预算增益。

## 可复查的市场证据与改判

- 先按[阅读与角色规则](reading-evidence.md)冻结任务完成条件、能推翻判断的事实和证据 ID。在看市场数据前冻结需求原话、完成条件及反例；为每个符合主报告准入的形态建立核验任务，包含新盲评、抽审找回及挽回项目。探索层明确标出未核，不得将已合格形态移到探索层规避核验。预算不足时列出未完成任务，整轮商业核验标部分完成。H3 的 support 至少一项对应明确的本形态付费原话。询价、其他商品购买或下载文件均不够。
- 市场查询状态分开记录为六类：**未查**（查询未执行）、**查询受限**（预算或接口原因，写明受限环节）、**已查未找到**（写明已查范围与实看条数）、**仅相邻**（填 adjacent_scope 与 transfer_limits）、**精准匹配**（representative_asin 已核）、**已有充分方案**（同任务现成方案覆盖，记入 H2 against 并主动查成功反例）。不得用「无同类成品」一类供给断言替代未查。
- 形态另填 marketplace（US）、query、带时区的 checked_at、variant、selection_reason、task_match。逐项对照用户、任务、对象、环境、限制与故障。商品匹配输入带 problem_id 和 form_id，market_ref 定位该次匹配和销量原始记录。不得借用其他形态的销量。历史窗口后的市场快照注明实际查证时间。
- checks.amazon_reviews.records 每条留独立 source_ref、asin、review_id、date（YYYY-MM-DD）、整数 stars、短引 quote、conditions、relation（direct 或 adjacent）、match、match_reason、outcome（failed 或 solved 等）。核过原始记录再填 reviewed 为 true。仅同障碍填 same_obstacle，失败另写 failure。定向低星样本不能估算市场失败率，主动查成功案例。
- query_complete 表示有匹配、销量及各项查证记录。traceable_reviews、matching_reviews、failed_reviews、solved_reviews、incomplete_reviews 分别列出可定位、同任务、失败、解决和不完整行数。market_complete 要求查询和逐条资料齐全。仅摘要、异步未完成、无明细或销量未知时保留缺口。程序只能校验归档字段和关联，复核者仍需打开来源。H2 支持需引同任务失败的 source_ref，成功反例放入 against 并解释 resolution。相邻供给需另写 transfer_limits。
- 程序初判填形态 initial_status，评审建议填 opportunity_status。两者不同时 override 填 reviewer、reason、refs（本问题有效证据 ID 列表）。decisions.jsonl 记录初判、建议、改判依据、自动限制和最终档位。以最终档位生成全部榜单，不手改导出。首页分开列热度、机会和最值得补证的形态，按补查能改变判断的程度排列，注明最低成本验证和反证条件。核对附录中的排除、缺口与覆盖偏差。

## 研究卡与行动建议

每个「优先研究」或「待验证」的形态输出一张研究卡（`demand_catalog.py` 自动生成 `research-cards.csv`）：先查哪一条事实（`first_check`/`cheapest_check`，来自 next_check）、当前依据（H1–H4 状态）、最大疑点（against 证据与 value_gaps 汇总为 doubt）、最低成本查法和停止条件（`stop_condition`，评审应明确填写何种结果足以停止）。每张卡只要求想清一件事：如果只再查一条事实，哪条会让我改变决定？

行动建议分三类，随待验证形态榜单输出：**继续推进**（证据与核验已齐）、**先澄清任务**（行为强但物理解法或购买方不清，先做区分测试，不排除非商品方案）、**优先补证**（缺什么查什么）。研究优先顺序与正式结论分开：每张卡写明「查到什么就停止」，查到低成本充分方案而及时停止也是有效决策，单列为排除收益。同档争夺有限预算时，先做能低成本排除整条错误路径的查证，再看已付代价、跨来源重复与买方证据。
