# 从素材到可复核的判断

## 采集与补全

首批按平台、接口、内容类型留存原始回包、请求 ID、采集时间和版本。按[采样要求](platform-sampling.md)核对计划格。用下列命令冻结已归档运行，检查 coverage.json 中各字段的非空数。按每个入口检查标题、正文、作者、链接、时间、根帖和媒体。字段存在仍须抽看是否截断。正文为零或明显偏低时，抽取同 ID 详情，记录接口缺失、原帖无正文、媒体帖、删除、失败或已取回。原样本与补全版分开冻结，禁止拼接不同作者、帖子或版本。

```sh
python -B scripts/prepare_rescreen.py --run-dir run --output-dir .
python -B scripts/semantic_review.py --input snapshot/ready.jsonl --output-dir posts
python -B scripts/semantic_review.py --input snapshot/comments.jsonl --output-dir comments
```

预算沿用[采集规则](collection.md)，单轮默认 $3，保留约 $1.50 给固定对照、定向补证及市场核验。卖家精灵另记额度。逐批记录已知免费、付费、失败、未知费用和前后余额。可用 --balance-delta-micro 传入前后余额差（微美元）。按 call_id 核对重复及跨批请求，用 unique_known_micro 查看已知去重小计，unexplained_micro 查看未解释差额，未对账时保留差额和已知小计，禁止将差额归因或声明等预算。按每条有效新增正文、评论、独立证据的成本决定是否续采。

## 统一批次与续跑（日常默认）

每轮只用一个冻结输入和一份阅读计划。`semantic_review.py` 首次运行时生成队列并写入 `reading.json`（含 `plan_fingerprint`，绑定输入、种子、模式和批次大小）；此后在同一输出目录续跑只复用该计划：不重排、已提交判断不重算，批次编号保持稳定。输入、种子或模式改变时脚本拒绝混跑——要么换新目录，要么显式传 `--replan` 重建并注明原因。回执可带 `batch` 字段，与计划分配不符时拒绝充数。

回执在提交时由脚本绑定版本、层级和原句：不得重打元数据，不得用推断补齐原话。未提名的材料可选一个原因（`no_task` 无具体任务、`promo_only` 仅推广、`already_solved` 明确已解决、`out_of_scope` 范围外、`missing_context` 上下文不足）并点选对应句段；已解决可同时作为旧问题反例；未回复保持未读。同一原因在同一轮被无差别大量使用时，`reading.json` 的 `no_candidate_reasons.default_veto_review` 会列出复查提示；抽查应覆盖被放弃的材料，避免只审幸存者。

`reading.json` 的 `report` 分报四个数：planned（计划条数）、preview（只读标题或摘要）、full_read（正文或评论实读）、semantic_passed（语义通过）。标题预览只用于决定是否展开；要形成行为结论必须看足上下文，核对否定、更新与结局。中断续跑复用同一运行、队列、回包和已提交判断；对结果未知的付费请求先查账或标受限，防止重复计费。

## 实际阅读

方法比较按原排序、平台及来源轮转、易漏复核和分层随机抽审分配预算；现行生产策略作为基线保留。保留原版 reading_plan.py 的 A/B 对照，日常研究不要求先选 A、B 或 discovery。semantic_review.py 可接收已分层的原始行子集或 reading_plan.py 导出的 queue.jsonl（复用原排队顺序时加 --keep-order），默认按显性分排列。

**发现入口分配（首个实验方案，实测后再决定是否替换默认值）。** 在并行实验加 `--discovery`，按四个原帖阅读入口交织分配实读预算：

| 原帖阅读入口 | 首轮建议实读条数份额 | 重点寻找 |
|---|---:|---|
| 明确求助或失败 | 40% | 明确对象、任务、条件和卡点 |
| 已采取行动 | 20% | 改装、绕路、反复清理、额外步骤、被迫放弃 |
| 已付费仍有困难 | 20% | 换购、退换、耗材、兼容配件、买后继续补救 |
| 低排名与新来源探索 | 20% | 低互动、无典型关键词、来源少见、已有办法但仍有代价 |

- 普通评论另列实读预算，首轮沿用约 10% 的预留；实验双方保持相同。
- 一条材料可命中多路，只消耗一次实读预算，保留所有命中和首次选入来源。
- 「已付费仍有困难」入口的归组只是注意力提示：付款与失败表述在同段出现不自动构成购买失败，实际购买对象和失败结果由阅读回执确认。
- 匹配仅作线索，未命中不排除。预先冻结种子、时间上限和阅读预算。ranked.jsonl 记录每条素材的所有命中和排名，严禁提供给盲读者。无文字的素材另走可复看画面流程。

**先保证可触达，再分余量。** discovery 模式按以下顺序分配：

1. 先给每个有可读库存的入口安排首条可读材料，保证每个入口都被触达；入口内超长材料延后到队尾并保留原因，不静默截断，不只挑最短帖。
2. 再按上表份额交织分配余量；某入口库存耗尽时，其份额按其余入口的权重比例转移并记录转移。
3. 没有合格库存或预算容不下时，在 `reading.json` 的 `reach` 段报告每入口的可读库存、实读条数、字符、目标份额、欠额、延后条目及原因；份额为零实读的入口标 `untouched:true`，视为本次未测，不得计入该入口的发现能力比较。

普通评论预算内优先给已读根帖的首轮评论，按同入口轮转平台、日期、来源和长短文本。买与坏在同段出现不自动构成购买失败；回执按 attempt、result、residual 分开记录。

只给阅读者 reading.json 当次列出的 read-*.jsonl，分批实际阅读，记录耗时。每条回传一行，原样复制平台、ID、layer、version。每个独立问题在 decisions 中各写一项，无提名也写一项并说明原因。未知填 null。quote 必须连续取自本版，follow_up 写明补证价值或停止理由。例如

```json
{"platform":"Reddit","id":"p","layer":"body","version":"复制包内版本","reviewer":"reader-a","decisions":[{"who":"租客","task":"固定薄板","obstacle":"滑脱","attempt":"购买夹子","result":"仍滑脱","residual":"薄边夹不稳","candidate":true,"quote":"I bought a clip but it still slips.","follow_up":"核对板厚与同款正常案例"}]}
```

```sh
python -B scripts/semantic_review.py --input snapshot/ready.jsonl --reads posts-log.jsonl --output-dir posts-next
```

续跑使用相同参数及累计回执。只计算 verified-reads.jsonl，分报已核层级、过期、无文字、未读及受限。保存每批原始回执，复用同一版本只算一次。正文改变任务时记录前后结论、改判依据。辨认显性困难、实际尝试、购买对象、结果和剩余问题，区分原话、事实、推断与设想。称隐性发现时说明去掉该行为后是否仍可由文字抱怨得出。标题或摘要不能证明尝试结果。需要时补画面及替代解释。对已选方向主动查原作者更新、独立购买失败和已解决反例，另抽普通评论发现新任务。定向材料单列，禁止回填固定对照分母。

## 进入需求库

归档用 platform 与原始 id，另存 parent_id 直接上级、thread_id 根帖、thread_source 恢复方式、published_at、edited_at、collected_at、content_version。时间带时区，对象格式快照含起止时点，旧版数组窗口为左闭右开。后编辑版本且无截止日前原文时只作后验验证。无法恢复根帖时不计串。已知根帖冲突先查原始回包。对照组只合并本组各层已核回执作为 reads.jsonl，并以同一快照传给 demand_catalog.py。

按[价值评审](demand-value.md)逐条写 evidence。核实同一用户类型、对象、任务、条件、故障与目标后填 same_task。role 可用 firsthand、suggestion、hearsay、resonance、counterevidence、purchase_concern。仅同任务、语义 checked 或 corrected 的 firsthand 计亲历。一个作者可有多条记录。保留原话和连续子引，举例

```json
{"evidence_id":"e1","platform":"Reddit","id":"p","type":"text","quote":"I bought a clip but it still slips.","role":"firsthand","same_task":true,"summary":"买过夹子仍会滑脱","semantic":{"status":"checked"},"action_quote":"bought a clip","purchase_quote":"bought a clip","purchased_object":"clip","result":"failed","result_quote":"still slips"}
```

result 仅在明确时填 failed、unresolved、solved。未知省略。建议不等于采用，求文件、询价、购买其他商品分别用 intent 的 file、price、other_purchase。明确愿付费或已购买该形态才用 willing_to_pay 或 paid_for_form，并填 intent_form_id 与 intent_quote。核对购买对象与付费目的。

按 participant-evidence.jsonl 回溯每条证据。needs.csv 的 firsthand_authors、actor_authors、paid_failure_authors、unresolved_authors、solved_authors 按问题内平台与账号去重，多角色可交叉，跨平台不可宣称独立人数。known_threads 为可定位的不同根帖数。独立串另按[热度算法](hotness.md)复算，热度包的作者、根帖、时间和引句须与亲历行一致。保留旧人数到新人数的逐条差异和原因。
