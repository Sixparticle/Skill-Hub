# 需求价值评审与独立双榜

当期采集、离线新评和报告导出使用 `review.json` 顶层 `"value_protocol":"value-v1"`。先按[评审协议](review-protocol.md)判断需求是否发生、小件能否介入，锁定原票后再看市场资料。旧档原判和新评分别保存。脚本只核对记录与引用，评审人负责证据含义、同源和实际查证。

## 提名与证据

先执行 [trials.md](trials.md) 的快照步骤。保留原始请求及样本。固定对照与定向材料见 `supplemental.jsonl`，不得加入广采分母。每个问题及形态沿用稳定 ID。场景、任务、障碍相同但完成条件不同，用 `constraint_key` 明示关键差异。复用旧问题编号在前，首次发现及补强入口记入 `sources[]`，研究方法记入 `methods[]`。相同证据和形态复用各自 ID。

- 每条证据填 `evidence_id`、`platform`、样本 `id`、`type`、`role`。文字类型为 text、comment、caption、speech、subtitle，必须给出可在快照连续找到的 `quote`，另留原链接、中文 summary 和 semantic.status（checked、corrected 或 pending）。缺少语义复核不进入高价值榜。口述和字幕须将可复核原文存入对应样本，并标时间段。作者、时间和原文以快照为准。评论可提名，正式推荐需支持同一障碍的原帖或原创视频。
- 可见动作类型为 visual。原样本须有视频版本 `video_version`、秒数 `duration_s`、`frames_available:true`、可复看链接、作者和日期。冻结后查 `visual.jsonl`，证据填相同版本、`start_s`、`end_s`、`action`、`outcome`、`continuity`、`reviewer` 和 `reviewed:true`。无可复看画面不得填已复核。禁止用观察描述拼造引句。区分必要动作、剪辑与实际失败，画面不证明情绪或购买意愿。纯画面提名单报，不进入现行文字计数、当期对照和亲历人数。
- `inference` 和 `hypothesis` 记录关联事实、其他解释和推翻条件，只生成查证任务。视频、字幕和同作者的解释不重复计算人数。查证有困难记未知。只用当期审核通过的文字亲历记录生成热度输入。
- 合并在评审前完成，复核 `merged-review.json` 中的证据、反证、形态、别名和 `merge_conflicts`。有分歧时查看原记录，重新裁决后另存一份统一的评审输入，不拼票。不同形态不得借用彼此的验证结果。合并后热度证据按统一 `heat_key` 重新去重、复算。

## 逐项判断

记录当前做法、发生频率、额外步骤、耗时、失败后果和放弃成本。区分一次性投入与持续负担。只有同一条件下频率和单次耗时都有依据时才估计累计成本。

| 位置 | 问题与需要主动寻找的反例 |
|---|---|
| 问题的 H1 | 有何损失、返工或累积负担？是否必要工序或个人偏好？ |
| 形态的 H2 | 目标场景、约束和已有解法还留下什么缺口？简单技巧或现成商品是否已足够？同一解法跨形态复用须核对完成条件 |
| 形态的 H3 | 谁为什么会为这个形态单独付费？已有购买可能只为其他任务。DIY、销量、同障碍好评都不能单独证明动机 |
| 形态的 H4 | 完整任务预计能否净改善？另填 baseline 当前做法、benefit 预期收益、burden 安装清洁收纳等新增负担、test 可观察验证方法。拟议效果必须注明待实测 |

各项独立填 status（supported、mixed、pending、insufficient）、support 和 against（证据 ID 数组）、reason、scope、next_check。支持结论须有可追溯支持，H1 至少引用一条有效使用证据。H2–H4 还可引用本形态已核记录的 source_ref 或 market_ref。存在反证仍判支持时填写 resolution 解释适用边界。反证足以否决时记录 veto 和依据，将形态置为暂不推进。问题真实不代表 H1 必然通过。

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

- 先按[阅读与角色规则](reading-evidence.md)冻结任务完成条件、能推翻判断的事实和证据 ID。H3 的 support 至少一项对应明确的本形态付费原话。询价、其他商品购买或下载文件均不够。
- 形态另填 marketplace（US）、query、带时区的 checked_at、variant、selection_reason、task_match。逐项对照用户、任务、对象、环境、限制与故障。商品匹配输入带 problem_id 和 form_id，market_ref 定位该次匹配和销量原始记录。不得借用其他形态的销量。历史窗口后的市场快照注明实际查证时间。
- checks.amazon_reviews.records 每条留独立 source_ref、asin、review_id、date（YYYY-MM-DD）、整数 stars、短引 quote、conditions、relation（direct 或 adjacent）、match、match_reason、outcome（failed 或 solved 等）。核过原始记录再填 reviewed 为 true。仅同障碍填 same_obstacle，失败另写 failure。定向低星样本不能估算市场失败率，主动查成功案例。
- query_complete 表示有匹配、销量及各项查证记录。traceable_reviews、matching_reviews、failed_reviews、solved_reviews、incomplete_reviews 分别列出可定位、同任务、失败、解决和不完整行数。market_complete 要求查询和逐条资料齐全。仅摘要、异步未完成、无明细或销量未知时保留缺口。程序只能校验归档字段和关联，复核者仍需打开来源。H2 支持需引同任务失败的 source_ref，成功反例放入 against 并解释 resolution。相邻供给需另写 transfer_limits。
- 程序初判填形态 initial_status，评审建议填 opportunity_status。两者不同时 override 填 reviewer、reason、refs（本问题有效证据 ID 列表）。decisions.jsonl 记录初判、建议、改判依据、自动限制和最终档位。以最终档位生成全部榜单，不手改导出。首页分开列热度、机会和最值得补证的形态，按补查能改变判断的程度排列，注明最低成本验证和反证条件。核对附录中的排除、缺口与覆盖偏差。
