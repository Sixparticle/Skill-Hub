# 项目数据契约
`assets/project-template.json` 是空白结构；所有数组用真实项目内容填充。数据以JSON UTF-8保存，ID在同项目内稳定。不要在实际项目中保留示例ID。

| 字段 | 结构与要求 |
|---|---|
| project | name、version、date、market、currency、quantity（首批台数正整数）、cumulative_quantity（摊销台数正整数）、cost_basis（含税/物流/报价范围）、summary、mechanism（完整工作原理及机制）、integration（模块接口与兼容性结论）、sourcing_strategy（各组件分工和独立比价策略） |
| requirements | id、kind（must/preference/delegated/unknown）、text、status、basis（用户/AI假设及依据） |
| sources | id、title、url（可为空，仅内部资料）、date、grade（E1–E5/T/L）、supports（实际证据内容）、limits |
| components | id、parent_id（根为null）、name、function、tier（S/A/B）、reason、dependencies（组件ID数组）、constraints、options（对象数组：name/material/process/spec/cost/tradeoff/source_ids）、recommendation、fallback、status、source_ids |
| decisions | id、component_ids、question、choice、alternatives、reason、status、source_ids |
| costs | id、component_id（非部件费用可null）、name、category（material/assembly/packaging/overhead/one_time）、quantity（每台数量；一次性项目为整批数量）、unit、currency、low/base/high（单位价格或null）、grade、source_ids、basis（数量/税运/范围）、included_in（已包含于另一成本行ID，或null） |
| suppliers | id、name、type（specialist/odm/ordinary/lead）、location、location_type（factory/rnd/registered/unknown）、website、contact、capability、fit、status、group（关联组ID，不明则空）、quote、source_ids、next_action |
| risks | id、component_ids、risk、severity、test、pass_criteria、owner、status、source_ids |
| rfqs | title、recipient_type、body（完整可复制询价文字） |
| roadmap | step、action、gate、owner |
| audit | method、findings（字符串数组）、remaining_gaps（字符串数组）、status（draft/conditional/reviewed）、score（人工分数或null） |

所有字段均建议填完整；未知用null/空字符串并在依据或缺口说明，不填虚假数据。成本低/基准/高分别为可空的单位价；未知行在汇总中只算已知小计，并列未知项。`included_in` 行不计入合计，不能连锁包含。采购成本行不应同时出现父采购组件和其子件，除非子件明确标为已包含；独立表面处理可作为同一组件另一成本行，basis说明不重复。

`source_ids` 必须引用现有来源。E1/E2/E3价格需至少一条对应层级的证据；E4/E5至少写假设和局限。厂商经核验的记录至少有真实来源链接；未核实线索不可写成已验证。脚本只检查结构与数值，不判断网页事实真伪。

未调查的费用类别必须添加明确的未知行（null）；确实不适用时注明不适用原因并填写0，不能用空类别暗示免费。

## V1.1 扩展（新任务必填，旧任务显式迁移）
- project: `cost_market`（默认 CN；仅用户明确改变采购市场时修改）、`decision_summary`（推荐/简化路线、主要风险、优先对接对象、下一步）、`selected_route_id`。`cost_basis` 说明独立材料/部件/必要工艺采购口径及排除项。
- sources: 价格来源新增 `price_market`（CN或实际采购国家代码）、`price_basis`（domestic_quote/domestic_bulk/domestic_comparable/domestic_input/china_export/domestic_sample/foreign_retail/other），`price_detail`（规格、金额、单位、MOQ、税运、渠道及日期）。技术T不需要价格字段。中国出口/国内样品只能线索，不能独立支撑E1–E4。引用价格证据时必须与采购市场匹配；E4引用至少一个合格国内市场价格输入（E1–E3或有明细的E4 domestic_input）。
- components: `research_scope`（独立问题或复用的系统ID）、`validation_priority`（critical/normal）。研究等级与验证优先级分离。
- costs: `model`（E4的国内价格输入、用量、计算和假设；其他可空）；E5已知金额必须标明占位。`material` 只计独立BOM。其他类别单列，不计算推定整机报价。
- routes: 每项 `id,name,mechanism,experience,complexity,conditions,upgrade_trigger,source_ids,delta_costs`。`selected_route_id` 指基准采购BOM，基准路线delta为空；其他路线以相对于同一采购BOM的可追溯部件差额列 `name,low,base,high,source_ids,basis`（各场景每台人民币增减额，可负或null；不要求差额单调，但净成本区间应单调）。不适用的路线可说明排除原因，不强行虚构估价。差额未知则总价未知。
- savings: 重点成本项 `cost_id,alternative,delta_base,tradeoff,condition,source_ids,negotiation`，delta_base为与基准相比的每台增减（负数为节省、null为待定）；不自动将不相容方案的降本相加。覆盖最高3–5个已知材料成本项（不足则全部）。
- stages: `stage,scope,low,base,high,basis,gate`（阶段独立增量人民币预算、null未知；P0/EVT/DVT/PVT按实际适用性；不与one_time重复累计）。
- supplier_search: `area,queries,coverage,gaps` 数组，记录实际本地搜索及扩围依据。
- `audit` 增加 `complexity_review`、`cost_review`（结论及缺口）。脚本检查结构与声明的市场/渠道，不验证网页真实性、技术可行性或报价。

## V1.2 必填扩展
- project: `skill_schema: "1.2"`（区别于项目version）；`price_research_access` 为 available/limited/unavailable，limited或unavailable写 `price_access_limit` 真实限制。
- 独立材料costs行增加 `procurement_type`（standard/custom/mixed/raw/process）、`classification_reason`、`spec`。E5有金额时 `assumption` 必填。仍用原costs字段，父采购行只计一次。
- `breakdowns`：每个custom/mixed及E4材料采购行必有一项；`cost_id, method(build_up/market_benchmark), scope, reconciliation, inputs`。inputs每行 `id,name,kind(standard/raw/process/service/allowance/specialist_margin),spec,quantity,unit,currency,low,base,high,grade,source_ids,basis,assumption,input_calculation`。数量为一个采购组件的用量，low/base/high为该输入单位价格。非标必须包含standard/raw、process/service、且一行specialist_margin（可未知；若已含且不再增加须解释0）；allowance为其他明确损耗/情景成本。E1–E4输入必须有对应等级合格国内证据，E4仅允许透明的输入单价换算并填input_calculation；E5非空金额写assumption。market_benchmark以独立整件采购价格为BOM、拆解作对照；build_up各情景父单价等于所有输入小计，未知传播（null），允许E4或E5，禁止把直接价格标签E1–E3用于加总模型。E4父行必须build_up。内部成本（不含专业厂增量利润）和利润单列，不加到整机BOM。
- `price_searches`：目标 `cost_id,input_id`（整件行input_id为null；否则为拆解输入ID）；`channel`（wholesale/manufacturer/vertical/domestic_retail/process_market/public_disclosure）、`stage`（exact/comparable/input）、`venue,query,date,outcome(evidence/lead/no_match/blocked/unavailable),detail,source_ids`。所有standard/raw/process整件行和standard/raw/process/service输入必有日志；E1–E4需有实际证据日志对应来源；E5或standard整件E4在可用/受限时至少三类国内渠道及exact和comparable，完全不可用时有真实障碍日志。查询可共享但每个目标要有映射，禁止编造日志。逐件补价沿用现有字段。用 `price_detail` 和 `basis` 记录SKU、实际订购量、适用档、包装、可供数量或交期、税运及已涵盖工序。用 `input_calculation` 留模型换算。未核实的目录牌价用 `lead`，按[国内补价专项](cost-research.md#国内补价专项)处理。
- `mechanism_search`：`principle,query,result,screening,source_ids`，记录不同底层原理的实际检索与筛选；锁定路线的项目说明限定范围。
- 新脚本 `--check-only` 先检查强制项；错误须修正或明确实际阻碍后重跑。有效覆盖按独立BOM金额计算：E1–E3按整件金额，E4按可追溯输入金额乘每台组件数量（封顶父成本），E5不计。未知成本单列，分母为已知预算。覆盖未达建议目标或标准件未获可比价时标记不完整，不虚构价格。

## V1.2.2 opt-in price evidence records

Set `project.price_evidence_protocol: "1.2.2"` on a project to require a structured record on each E1–E4 evidence source. Older 1.2 records continue through the original gate without silent conversion. The structured record supplements the original URL, classification, supports, limits, and price detail. It is verified against declared conditions only. Reviewers still open the source.

- All prices: `record_type, sku, unit, unit_price, currency, tax_status, logistics`. `record_type` by E1/E2/E3/E4 is `quote / bulk_sku / comparable_bulk / input_rate`. `tax_status` is `included/excluded/unknown`; note pending normalization wherever the rate feeds a budget. The price must be a number and positive. Currency must match the project.
- E1–E3: additionally record `order_qty, tier_min, tier_max` (`null` allowed for open-ended), `moq, increment, supply`. `supply.type` can be `stock` with physical `qty`, `published_lead` with the page's fulfillment/lead-time statement (never classify advertised total supply as stock), or `confirmed` with quote basis. E2 cannot claim an exact usable price when fulfillment is unavailable, only implied or below the order. E3 may leave increment null if the listing omits it and increment_note records the gap. E3 also needs `comparison_limits`.
- E4: record `rate_scope` and `conversion`, and continue using the per-input formula. This supplement verifies existence/shape of the calculation trail. It does not adjudicate conversions, whether a reseller will split a pack, or whether a price covers the stated machine cycle.
- The report shows cost evidence coverage, sourcing gaps and a stage decision up front. Links to sources stay accessible when opened from disk. Optional `research_rounds` and `cost_research_followups` render below the coverage table. Keep artifact completeness, cost evidence status and engineering readiness separate.

## V1.3 候选—证据—成本链路

`project.skill_schema: "1.3"` 启用本章校验；`"1.2"` 项目继续按原规则运行，脚本提示迁移而不报错。新字段全部可选，未填写的组件按旧口径处理；显式迁移指改写 skill_schema 并为关键组件补齐链路字段，逐件补齐过程记入项目 version 说明。

- components.options 每项新增可选字段：`id`（组件内唯一，如 `C12-abs`，供成本行反向引用）；`task_refs`（该候选对应的要求/约束ID数组）；`conditions`（工况与证据适用性：接触/承载/失效方式、与产品实际条件的差异、待实测项）；`boundary`（比较边界：功能范围、采购规格、批量、验收标准、税运）；`screening`（对象：`status` 为 `retained` 已比较保留 / `eliminated` 已淘汰 / `pending` 尚未完成同口径比较 / `withdrawn` 已撤回，`note` 记已知与待验证、淘汰或撤回理由；硬门槛淘汰必须给理由）；`selected`（布尔，每组件至多一个，推荐应与之一致）；`cost_refs`（该候选自己的成本行ID数组）或 `shared_cost_note`（与选定配置共用共同输入的说明及复用依据）；`abs_exclusion_reason` 只在组件级记录（见下）。
- costs 新增可选字段：`option_id`（引用所属候选的 option id）与 `accounting`（`bom`=基准采购账，默认；`alternative`=互斥候选的独立账本，不进入基准BOM合计与覆盖率分母）。同一组件互斥候选分开建账：至多一个候选的成本行计 `bom`；`alternative` 行的拆解与查价照常完整记录。保留候选的成本引用既可指向自己的账本行，也可与选定配置共用 BOM 行并在 `shared_cost_note` 说明。
- savings 新增可选字段：`status`（`active`/`withdrawn`，默认 active）；`withdrawn_reason`（撤回理由，withdrawn 必填，撤回记录保留可追溯且不再作为议价抓手展示）；`alternative_cost_id`（替代配置成本行ID，填写后脚本按两侧基准单价×数量复算差额）；`estimate_basis`（无替代成本行时必填：工程假设、口径与待核条件）；`boundary`（两侧对齐的边界说明）。active 且 delta_base 非空时：有 alternative_cost_id 必须复算一致；无则必须给 estimate_basis，报告显示为条件性估算差额而非已核节省；引用的成本行基准价未知时不得写成节省额。
- project.preferences：`{"material": {"plastic": "普通ABS", "active": true, "scope": "…", "basis": "…"}}` 或 null。active 时拟用塑料的组件应包含普通ABS候选；证据支持排除时在该组件记 `abs_exclusion_reason`，脚本对缺失项提示，人工审核必须复核；未启用时评估次序由产品需求与证据决定。
- 组件级的 `abs_exclusion_reason` 说明该组件为何不评估普通ABS（如需透光、耐温或已有证据过硬门槛）；候选级淘汰理由仍写在 `screening.note`。
- 脚本在 cost-summary 与报告首屏输出候选比较就绪度摘要（保留/淘汰/待比较候选数、撤回差额数、缺成本引用候选）；结构校验通过后，证据是否真正适用、候选是否漏查仍由审核者判断。

### 模型证据复核

完成脚本校验后，模型将影响选型、成本差额或供应商推荐的关键结论逐条记入 `audit.evidence_review` 数组。每条包含 `conclusion`（复核后的结论）、`status`（`supported` 证据支持、`conditional` 条件性、`unresolved` 未解决）、`applicability`（原始证据支持的部分与适用工况或采购条件）和 `source_ids`（现有来源 ID；没有来源时用空数组）。`supported` 至少引用一条来源；`conditional` 和 `unresolved` 必填 `gap`（证据缺口）和 `next_step`（待询价或待实测事项及改判条件）。

HTML 与生成的 `audit.json` 分列脚本校验和模型证据复核。旧项目缺少该数组或数组为空时，显示「待复核」，仍可生成报告。脚本检查复核记录的字段和引用，证据对产品是否适用由模型核对原材料后判断。
