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
