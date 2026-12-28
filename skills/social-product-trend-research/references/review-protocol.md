# 评审协议：提名、盲审与裁决

新评的评审协议遵循[双榜与证据规则](demand-value.md)。画面用版本、起止秒和复核记录替代文字引句。以下原句规则仅适用于文字；推断不能充当证据。

适用于离线重筛、盲审和裁决。协议版本写入试验清单，评审只依据本组可见材料。
脚本校验字段、评审编号独立性、引文定位和去重，不代替语义判断。

## 一、三层判定分开记录

同一件事要分三次回答，任何一次都不能替代另一次。

| 层次 | 问题 | 结论取值 | 缺证据时 |
|---|---|---|---|
| 需求真实性 | 用户是否真的遇到这个问题 | 真实 / 存疑 / 不成立 | 证据不足留在存疑，不计核心指标 |
| 小件可介入性 | 小件能在哪一步改善 | eligible / pending / excluded | 写明下次要核什么 |
| 市场供给缺口 | 市面方案是否仍有缺口 | 优先研究 / 待验证 / 暂不推进 | 未查、未命中、销量缺失、已充分覆盖分别记录 |

**需求真实不等于市场有缺口。** 已有成熟商品、已有 DIY 方案或查不到销量，都不能单独把需求改判为不成立，也不能单独认定存在开发缺口。缺商品参数、未搜到精准商品、查不到销量，一律记为「未核」，不得当作缺口成立或缺口消失的证据。

**形态筛选按最终交付物判断。** 在市场研究前按[评审阶段产品方向排除](screening-rules.md#评审阶段产品方向排除)处理成熟通用品同形态开发、整包和明显季节性用途。成熟通用品同形态标为 `mature_common_same_form`，直接排除并记「暂不推进」。原帖支持的真实需求仍保留在需求库。

### 引文、语义与主表单行

- 引文定位与中文语义核验分开：引文必须能在冻结原文连续找到，中文归纳还必须写清谁要做什么、对象是什么、有什么限制。引文命中不等于语义正确。
- 保留原句、样本 ID、来源和改写理由；把原帖已表达的需求与分析者提出的形态假设分开，假设单列在形态字段，不写进需求归纳。评审对意图有分歧或证据不足时标为语义待核。
- 主表可见的同一行要交代使用场景与对象、要完成的任务和具体障碍。CSV 用 `usage_scene`、`target_object`、`task`、`obstacle`、`main_line` 等独立字段，HTML 可合为一格分行显示；原型状态、征求反馈、市场供给和排除理由各归对应字段，原帖未交代的标为待核。无回执时不得写「市场无同类成品」。
- `scripts/report_quality.py` 检查意图误读、主表可读性、背包整包排除与季节性排除并输出 `quality-issues.csv`；`scripts/demand_catalog.py` 在导出时同步带上这些字段和汇总计数，详见[报告质量五项校验](report-quality.md)。

## 二、提名

阅读者逐条读完原文后提名候选。提名时只写原帖或评论里能定位的句子。

- 一条候选 = 一个场景、一个任务、一个障碍。同义描述合并为一个需求。
- 同一问题下的两种解法仍是同一个需求；形态分开判断。
- 引文必须能在材料原文里连续找到。省略号拼接的引文拆成多段，分别核对。
- 只在评论里出现的需求单独标记 `comment_only`，正式推荐另需合格原帖或视频。
- 历史已知问题照常提名，另记历史关系。

## 三、盲审

两位评审各自独立阅读本组可见材料。材料中隐藏组别、阅读顺序、推荐结论和另一位评审的判断。

1. 先只读原文，判断需求是否真实、小件能否介入具体环节。此阶段不看市场材料。
2. 锁定判断后再看市场材料，判断形态档位。
3. 每票记录：评审编号、判定、引文、理由、所依据的材料编号。

两票冲突时由不同于两位评审的第三人裁决，记录改变判断的证据。只有一票、评审编号相同、意见分歧但没有独立裁决的候选，不得计入已核小计，正式差值留空。

一致率和 Cohen's κ 用裁决前的两票计算，记录级和问题级分开。κ 无法计算时写明原因。

## 四、裁决

裁决人只处理两票冲突的候选，记录最终判定和改变判断的证据。裁决不得回看另一组的材料，也不得看到另一组的结论。

## 五、记录格式

```json
{
  "problem_id": "p1",
  "scenario": "通勤",
  "task": "拉上背包拉链",
  "obstacle": "夹住内衬",
  "need_status": "confirmed",
  "final_decision": "eligible",
  "intervention": "可拆挡布片",
  "test": "同负重下比较夹布次数",
  "usage_scene": "通勤背背包", "target_object": "背包拉链与内衬",
  "prototype_status": null, "feedback_request": null, "market_supply": "未核", "market_evidence": null,
  "exclusion_reason": null, "unverified": "内衬材质与拉链型号待核",
  "evidence": [{"platform": "Reddit", "id": "post1", "quote": "zipper catches the lining",
                "summary": "拉上通勤背包拉链时夹住内衬", "source_url": "...", "sample_id": "post1",
                "semantic": {"status": "checked", "intent": "拉链夹布", "rewrite_reason": null}}],
  "forms": [{"id": "f1", "form": "背包内衬挡片", "form_type": "non_whole_part",
             "opportunity_status": "待验证", "market_due": true, "market_status": "not_checked",
             "solves_obstacle": "拉链夹住内衬", "fit_evidence": "夹装于拉链内侧，不改整包结构",
             "compatibility_limits": "不同拉链齿距适配待核",
             "reason": "兼容范围未核实", "next_check": "核对不同背带连接位置"}],
  "history": {"relation": "history_first_seen", "prior_problem_id": null},
  "votes": [{"reviewer": "r1", "decision": "eligible", "reason": "..."},
            {"reviewer": "r2", "decision": "eligible", "reason": "..."}],
  "adjudicator": null,
  "review_gaps": []
}
```

- `need_status` 与 `final_decision` 分开：前者记需求是否真实，后者记小件能否介入。
- `opportunity_status` 只在形态上生效，取值为「优先研究」「待验证」「暂不推进」。只有「优先研究」可进入正式推荐复核。
- `review_gaps` 非空表示该候选未通过完整复核，不计入已核小计。
- 新增字段用于质量校验与导出：需求层的 `usage_scene`、`target_object`、`prototype_status`、`feedback_request`、`market_supply`、`market_evidence`、`exclusion_reason`、`unverified`、`seasonality`，证据层的 `summary`、`semantic`、`source_url`、`sample_id`，形态层的 `form_type`、`solution_scope`、`solves_obstacle`、`fit_evidence`、`compatibility_limits`。

## 六、禁止事项

进入优先研究前按[讨论基数与需求强度](demand-evidence.md)记录已核亲历及实际行动，结合直接或相邻商品评论、Amazon 搜索量和 Google Trends 复核。把相邻需求和同一障碍分开，记录反例和受限范围。社媒人数用于描述和补证排序。证据不足时保留原需求判定，形态留待验证。

- 用排序分数、热度等级或商品销量代替需求判断。
- 仅凭「这类商品已经很成熟」排除需求，或用引文命中冒充中文语义准确。
- 把分析者形态假设写进原帖需求归纳，或在原帖未给证据时写「市场无同类成品」。
- 把完整背包或无依据的整包方案列为可开发方向；把「帖子恰好在某季节发布」当成季节使用条件，或在未披露地点时推定常年低温市场。
- 用规则命中、关键词匹配或历史标签冒充盲审。
- 编造评审票据、引文或回测结果。
- 把另一组读到的材料当作本组证据。

## 七、跨期

同一问题在后续周期保留原问题编号。形态新增、升档、降档都写进改判历史：旧状态、新状态、日期、理由、证据编号、下一步验证。已交付方向有实质变化时沿用方向编号并记录更新。
