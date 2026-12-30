# 冻结历史、盲审与离线复算

**本文件不属于日常研究路径。** 历史重筛、新旧策略比较、配对统计、实验预登记与历次逐项验收清单只作维护和试验工具；仅当用户明确要求比较方法、回测或扩量试验时才进入本文件。日常研究从 [SKILL.md](../SKILL.md) 的统一入口开始，不需要先选 A、B 或 discovery，也不需要预登记实验。

新评的离线试验遵循[双榜与证据规则](demand-value.md)。旧档不改原判，新评另存台账。缺可比阅读投入的纯画面提名单列。

从 Skill 目录运行下列命令。只用 Python 3.10+ 标准库。输入、盲审材料和结果都留在本地运行目录，原始归档只读。脚本不发起采集，不做市场查询，不自动判断语义等价或报告准入。

## 选择试验

| 要回答的问题 | 证据边界 | 可报的结果 |
|---|---|---|
| 当初的清单是否判对 | `replay` 锁定原截止和清单，按[离线复判](collection.md#离线复判)逐形态回放 | 状态流转、历史问题补强、评论独有及缺口 |
| 能否从旧档读出更多 | `rescreen` 锁定原截止、可读原文、抽样框和阅读投入，可提出遗漏问题 | 同池两种排序的共有、各自独有、单位阅读量产出 |
| 换采样策略是否有效 | `live` 单独采集两组，各自冻结历史、证据及拟入选清单，统一问题 ID | 同额实付下首次可补证问题净增。费用或证据未齐留空 |

未提供问题台账时只做采集诊断。用 `null` 表示未知。问题、帖子、形态、热度和市场验证各自计数。不要把两份不同日期的旧档当成两组实时试验。

## 第一步　冻结可见历史

仅复核既有运行时，用 `--archive-index index.sqlite3 --run-id 已登记ID`。只取严格早于该截止的运行。相同截止不按名称分先后，找不到运行就停止。时区取分析窗口结束时间的偏移。可用 `--previous-run` 另查上次可比正式轮。对照试验在采集前只建一次快照，两组共用。

```sh
python scripts/trial_history.py --index index.sqlite3 --before 2026-10-31T23:59:59+08:00 --problem-ids prior.json --output frozen.json
python scripts/expansion_scorecard.py --run-dir run-a --history frozen.json --run-id a --output diagnostics.json --queue-output queue.jsonl
```

- `prior.json` 是已归并的历史问题 ID 字符串数组，须覆盖所声明的档案范围。先核同义、合并、拆分和不同形态。只有已核实没有历史问题才能传空数组。缺这份清单时仍可看内容重叠。
- 快照保存运行 ID、内容键摘要、问题 ID 和指纹。用可重复的 `--exclude-run` 排除已登记的同实验其他组或试跑。文件仅创建一次。对照共用截止、时区、来源范围、预先约定的排除清单及指纹。指纹校验防止误改，历史是否完整仍须复核。
- 核对 `archive_overlap` 中的全档、`prior_day`（不含同日）及可选的 `previous`。只在可查范围内说首次见到。ID、去跟踪参数后的链接及已核 `material_id` 任一相同即归并，链接保留视频查询 ID。旧档没有素材键时声明未完整去重。历史键只用于核查重叠，不跳过未读原文。

## 第二步　保存输入与阅读队列

新档用 `requests.jsonl`、`samples.jsonl` 和含 `window_start`、`window_end` 的 `coverage-plan.json`。每次尝试单独一行，含失败和空回包。保留唯一 `name`、正整数 `attempt_no`、`phase`、`endpoint`、`status`、`max_micro` 和 `meta.charged_micro` 或 `_treg.charged_micro`。单位为百万分之一美元，已核免费写 0。缺完整尝试编号时按文件顺序回顾，标为近似。广采用 `discovery`，首轮评论用 `discovery_comments`，固定对照、定向补证、市场核验另标阶段，均进总账。

样本保留 `platform`、`kind`（post、video、comment）、`id`、`url`、`author`、实际 `source`、`request`、`published_at`、`date_basis`、`language` 和可读标题、正文或文案。时间带偏移或使用 Unix 秒/毫秒。YouTube 保存核时字段与依据，如 `date_field=publishedAt`，相对时间或估算日期不计。评论缺独立链接时保留 `parent_url` 和评论 ID。保留同一 ID 多次回包，引用归到真正包含原句的版本。

旧档联读 `sample-index.json`、`screening-full-input.json`、`request-audit.json`、`summary.json` 和可选的 `comments-index.json`。可传 `--screening-audit` 按可初筛 ref 汇总原状态。原始回包与标准化行的统计边界不同。缺失作者、去重前可靠日期总量和后续费用不得推定。用 `--window-start` 和 `--window-end` 一起缩窗，分段左闭右开，末段含截止点，原费用与尝试次数不变。问题台账也要重新按子窗筛选，越窗引用会报错。

**先锁阅读投入。** `--queue-order auto` 在每条都有历史初筛分时按原分降序，否则保留采集顺序。旧档读 `score`，新档只读专用 `screening_score`。文件同时给出字符数、可用时的 `archived_rank` 及探索性 `priority_rank`。可显式选择 `archived`、`arrival` 或 `priority`。按 ref 或 ID 破同分。探索排序优先呈现亲历、操作、障碍和尝试，供补读及对照，不用来剔除记录。按相同阅读条数比较时另报字符量和实读时间。

1. 固定排序、抽样框、随机种子、原文版本和阅读深度。屏蔽分数、归组及原判，独立随机打乱，先记录两份判断与原句，再裁决分歧。记录级一致性和问题级一致性分报。模型代评需显式标明，正式采用仍需独立人工复核。
2. 每平台 5 条定向易漏抽查单列。另从原筛未过线或未读的可初筛记录，每平台分层随机抽 30–50 条。示例在 `scripts` 目录用 `from review_queue import stratified` 后调用 `stratified(rows, 30, 20261222)`。输入每行含平台 `platform`、唯一 `id`、互斥状态 `state` 和固定分段 `band`。保留层大小、抽取数、概率、权重、种子。按层总量加权，稀疏层报告不确定性。样本外缺文或未核时的不在抽样框。
3. 将 ID 对齐到[归档清单](archive-history.md)，同任务同障碍多形态只计一次。旧问题换名、新的解决方式、旧问题获补证及旧档重筛分别记录。购买担心与实操故障分开。无证据的假设不计入。保留反例和排除理由。

## 第三步　核对问题与检查点

将下列示例的值替换成实际数据，保存为 `review.json`。问题行中的证据必须真实定位到入窗可读样本。独立保留两位评审的原始材料。下例仅示范字段。

```json
{
  "mode": "live", "experiment": "sample", "variant": "a",
  "reading_protocol": "full-text-v1", "cohort_protocol": "same-window-v1",
  "rule_version": "small-item-v1", "history_key": "replace-with-fingerprint",
  "frozen": true, "blind": true, "review_complete": true, "ids_harmonized": true,
  "reviewer_type": "human", "frozen_candidate_ids": ["p1"],
  "posts_read": 1, "review_minutes": 4,
  "problems": [{
    "problem_id": "p1", "scenario": "通勤", "task": "拉上背包拉链",
    "obstacle": "夹住内衬", "origin": "new", "decision": "eligible",
    "intervention": "可拆挡布片", "test": "同负重下比较夹布次数",
    "evidence": [{"platform": "Reddit", "id": "post1", "quote": "zipper catches the lining"}],
    "forms": [{"id": "form1", "status": "待核尺寸"}],
    "heat_key": "p1", "heat": "pending", "in_report": false,
    "votes": [{"reviewer": "r1", "decision": "eligible"}, {"reviewer": "r2", "decision": "eligible"}]
  }],
  "remaining_reserve_micro": 1500000,
  "checkpoints": {"100": {"read": 1, "comments_read": 0, "review_minutes": 4,
    "reviewed": true, "comparable": true, "coverage_gap": true,
    "remaining_reserve_micro": 1500000, "next_max_micro": 50000,
    "remaining_list_calls": 300, "remaining_items": 17110, "list_yield": 65}}
}
```

- 来源 `origin` 取 `new`、`historical_rescreen`、`reinforcement`、`reclassified` 或 `new_form`。仅实时组可用 new，必须有广采证据。证据可加 `request` 指定来源。首次请求按实际尝试顺序取，入口独有按本问题所引广采入口判断，补证入口不夺走首次发现。纯评论发现另列，主报告另需支持问题的原帖或视频和形态。
- 判定取 `eligible`、`pending` 或 `excluded`。保留所有拟入选、待证和被否决项。两票不一致时保留两票，第三人填写 `adjudicator` 和最终判定。复核方式用 `human`、`model` 或 `mixed`。热度键与交付方向 ID 不同要存映射。进入主报告的项目写 `in_report`，市场核验完成才记 `market=verified`。
- `frozen_candidate_ids` 与交付前冻结的 `frozen_report_ids` 各自用去重问题 ID。报告精度另读 `report_votes`、`report_decision`、分歧时的 `report_adjudicator`。若一个问题拆成多个交付方向，另按冻结方向明细逐项计算报告精度，勿用问题精度代替。脚本仅校验字段和原句，评审对结论、来源独立性、语义合并和盲审过程负责。
- 每累计 100、150、200… 次广采尝试保存当时可见档案及台账。每个检查点只填该批的实读数、可比性、来源产量和阅读分钟。剩余预留指还没花的必要预算。剩余缺口已扣除其他入口可实现的净增。保留整轮去重实读量。脚本按输入末态去重，整轮事后重算会包含后来发现的重复关系，不能代替实时快照。
- `reconcile_unknown_cost` 先对账，`shrink_or_stop` 缩批或暂停，`review_incomplete` 先读完和复核。若缺来源、覆盖不足、独有产出停滞或单位支出收益下滑，按[费用保护](collection.md#每-50-次检查与费用保护)换入口或补缺。仅当连续两批可比、来源产量和预算支持才考虑继续。余下不足一批单列。任何输出均不自动发起请求。

## 同额比较

```sh
python scripts/expansion_scorecard.py --run-dir run-a --run-id a --history frozen.json --review review-a.json --output card-a.json
python scripts/expansion_scorecard.py --run-dir run-b --run-id b --history frozen.json --review review-b.json --output card-b.json
python scripts/compare_trials.py card-a.json card-b.json
python -B -m unittest discover -s tests
```

两组使用不同运行 ID，共用实验名、截止、阅读方案、样本范围、规则版本、评审方式、历史和预算上限。先固定相同累计支出位置的证据与账单，跨组同义合并只同步 ID。费用未结或不等时不得按比例折算。比较器给出共有、各自独有和净增，条件不足返回 `net=null` 及原因。一次净增只描述本次试验。稳定性、盲审精度和召回按[同预算对照](collection.md#预算与同预算对照)另用独立来源和时间留出验证。

## 离线重筛：四个入口

离线重筛按输入、阅读、判定、比较四步走，每步只读上一步封存的输入。

```sh
python scripts/prepare_rescreen.py --run-dir run-dir --output-dir exp --history frozen.json
python scripts/reading_plan.py --snapshot-dir exp/snapshot --variant a --output-dir exp/arm-a
python scripts/reading_plan.py --snapshot-dir exp/snapshot --variant b --output-dir exp/arm-b
python scripts/demand_catalog.py --review exp/arm-a/review.json --snapshot-dir exp/snapshot \
    --output-dir exp/arm-a/catalog --reads exp/arm-a/reads.jsonl
python scripts/compare_rescreens.py --arm-a exp/arm-a --arm-b exp/arm-b --output-dir exp/comparison
```

- `prepare_rescreen.py` 冻结输入：每条材料回查原始版本，按最早可核请求归属，复用 `expansion_scorecard.py` 的合格检查与 `trial_history.py` 的历史校验，产出 `manifest.json`、`requests.jsonl`、`samples.jsonl`、`ready.jsonl`、`comments.jsonl`、`unmatched.jsonl` 和费用对账。缺调用 ID 或费用显式标为未知。
- `reading_plan.py` 只排阅读：A 组沿用归档评分顺序；B 组用同一评分函数按 70% 原分、20% 平台与日期轮转、10% 低分探索分配，评论预留 10%。`--stage two` 按批次轮转剩余材料。两组共用种子、预算单位与排除清单。
- `demand_catalog.py` 出两库：真实需求库按问题去重，产品机会库按形态分「优先研究／待验证／暂不推进」，只有优先研究可进入正式推荐复核。`--registry` 登记跨期台账，同一运行登记两次不新增，不同内容拒绝覆盖。
- `compare_rescreens.py` 出对照：共用窗口、历史指纹、种子、预算与评审协议才可比；只按问题编号对齐，不共享另一组的证据。缺票、证据越界或投入不等时正式差值留空。

真实语料、原票和两库只留本机，仓库只放脚本、相对路径文档与合成测试。

## 排序与理解分开验收

同一冻结池、预算、模型与时间上限比较排序。保留校准和留出隔离，阅读包去掉历史标签、排名与答案。用[版本化回执](reading-evidence.md)实际阅读，两组在 review.json 写 model、time_limit_minutes、elapsed_minutes、snapshot_fingerprint，保持实读原帖与评论条数分别相同。按各自快照验证后将 verified-reads.jsonl 作为组内 reads.jsonl。每组先用 review.json 和 reads.jsonl 导出组内 catalog，汇总文件中的摘要指纹与实际输入必须一致。冻结候选、用词及原票，再做同义映射和独立盲评。没有实际回执禁止用队列代替。

第二组实验只比较相同正文的理解。第三组在同一版本按标题、正文、普通评论和定向评论逐步冻结，分报新增问题、补强、纠错和费用。独立抽核未提名材料与未补详情长尾。另由第二人用归档复核同一批商品的同任务失败、成功解法与决策变化。

记录前列提名核实比例、每百条实读的独立有效问题、每小时新增值得补证的方向和分层漏判，保留分子分母、真实耗时、超额与分歧。已知样本逐项解释保留、拆分、否决或遗漏。旧素材首次提名、新条件、已知案例和新问题分开。缺未见材料或上下文隔离时写明泛化能力未验证。未见材料上收益稳定且原有重要方向无静默遗漏后再考虑更换默认排序。
