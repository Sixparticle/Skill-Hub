# 固定本地归档与历期索引

新评的跨期台账遵循[双榜与证据规则](demand-value.md)。冻结原判，新评另存。归并后保留原编号、证据和反证，冲突裁决后再交付。

同一用户在同一台电脑上运行时，默认用家目录下的 `~/.social-product-trend-research/`。可在运行环境中把 `SOCIAL_PRODUCT_TREND_ARCHIVE` 设为长期使用的绝对路径。归档根目录独立于当前工作目录和 Skill 安装路径。索引 `index.sqlite3` 记录各期报告位置、样本标识与文件位置、已交付方向及首次和最近交付记录。原始响应和报告保留在各期目录，归档数据留在本地。脚本只需 Python 3.10 或更新版本的标准库。

## 三类 ID 与试验清单

内容、问题、形态三类 ID 分别维护，不把同一个 ID 复用到不同层：

- **内容 ID**：`samples` 表中的 `platform` + 内容 `id`（或规范链接 `url`）。同一素材的转载、跨平台同素材在核对后再归并，原始多条仍保留。 确认同素材后给各副本写相同的非空 `material_id`，按全局键归并。重复写入同一内容必须一致。评论按平台与评论 ID 区分，共用父链接时仍保留多条。
- **问题 ID**：按场景、任务和障碍归并，同一问题的不同措辞、产品形态、品牌不另设问题 ID；不同障碍或不同完成条件另设。
- **形态 ID**：挂在问题之下，整件、替换件、配件、套装以及作用环节或约束不同的做法分别建记录。

同窗对照按[试验清单](trials.md)另存冻结历史。问题关联只能指向本轮或截止更早的样本。ID 和链接同时给出时必须指向同一条记录，链接对应多个 ID 时补具体 ID。交付签名含形态，不能替代归并后的历史问题清单。

旧版 `samples` 表没有 `variant` 列，试验版本先用清单顶层 `variant`、`experiment` 字段或独立的 `trial-manifest.json` 管理，不要把试验候选直接混入已交付 `directions`。清单可附带以下可选字段，`archive_history.py record` 会写入独立表，旧清单不写这些字段仍可正常登记：

| 字段 | 写什么 |
|---|---|
| `variant`、`experiment` | 本轮采用的试验版本（如 `new-mix-3w`）与试验批（如 `wide-trial-20261218`） |
| `forms` | 形态记录数组，每项至少含 `id`、`problem_id`，可带 `name`、`role`、`status`、`notes` 等 |
| `problem_links` | 证据与问题的多对多关联，含 `problem_id`、`platform`、`id` 或 `url`，可带 `role`、`relation`。值域同评论判断：`firsthand`/`purchase_concern`/`workaround`/`counterevidence`/`other`/`none`；`relation` 可取 `supports`/`contradicts`/`context` 等 |
| `problem_relations` | 合并或拆分前后对应关系：`{"kind":"merge","from":"旧问题ID","to":"新问题ID","reason":"..."}`；拆分时每个 `to` 写一条，保留旧 ID 和旧证据 |

```json
{
  "run_id": "20261218T075934Z-example",
  "variant": "new-mix-3w",
  "experiment": "wide-trial-20261218",
  "problem_links": [
    {"problem_id": "dementia-night-wandering-alert", "platform": "Reddit", "id": "1ynmu5p", "role": "firsthand", "relation": "supports"}
  ],
  "problem_relations": [
    {"kind": "split", "from": "car-key-rattle", "to": "car-key-slot-gap", "reason": "任务与障碍由中控滑动变为座椅缝隙够不到"}
  ],
  "forms": [
    {"id": "dementia-night-alert-pad", "problem_id": "dementia-night-wandering-alert", "name": "离床感应垫+照护者分机", "status": "待补证"}
  ]
}
```

清单引用的问题 ID 和样本键必须可回查；`problem_links` 的样本需已在本轮清单或本地归档中。被删除或无权访问的内容按平台规则同步清理关联引用。

## 开始采样

- 实时采样或周报在规划前执行 `python <Skill目录>/scripts/archive_history.py start`，从返回的 `directory` 保存当期采集清单、原始响应、样本表和报告。保留 `run_id`，同时读返回的历期运行和已交付方向。需要重开对话或重试采集时，继续使用已知的运行 ID 和目录。只读查询用 `history`。预算估算和离线回测沿用对应流程。
- 优先复用历史运行中仍可访问、口径可比的样本。按需执行 `lookup /path/to/samples.json`，输入为含 `platform`、`id` 或规范 `url` 的对象数组。返回顺序与输入一致，每项列出能找到该样本的运行及文件位置。样本计数仍按采样规则执行。同一原帖的再次采集可追加快照，在历期发现净增中只计首次见到的合格内容。核实转载、跨平台同素材和无法仅靠 ID 判断的关系。遵循平台与获准用途的访问、留档及删除要求。
- 首次使用且索引为空时继续采集，标明历史覆盖从本期开始或只覆盖已登记档案。如掌握旧运行的实际路径，可按下方格式登记原目录，先由旧报告核对确实交付的方向及原始截止时间。无法读到的旧档说明范围。索引读写失败时记录错误，尝试修复或恢复，按实际历史覆盖标注本轮结果。

启用[跨电脑共享](shared-history.md)时，用 GitHub 私有清单核对和登记方向，本机索引登记运行与样本。

## 交付前排重

- 整理候选时逐条比对已交付方向的场景、任务、障碍、产品形态及别名。只要这四项实质相同，就沿用历史方向 ID。同一形态的同义词、品牌、颜色、不同帖子和单纯互动变化归在同一方向。对边界相近的方向，复核操作步骤、使用限制和证据，差异足以改变产品定义时才设新 ID。
- 已交付方向获得足以改变判断的证据，例如热度升级、待核障碍被证实或实质改变供给判断，可以作为旧方向更新，并写明本期变化。其余已有方向可用于热度榜、补证或用户指定的复查。主报告的新方向数量按实际排重后结果填写，可以为零。尚未交付的观察项达到收录标准时，注明由观察转入。
- 最终报告发出前再执行一次 `history`，把同时完成的其他运行也纳入比对。脚本校验重复方向 ID 和规范化后的四项字段，语义别名与相邻形态仍需在交付前复核。

## 完成后登记

报告和相关文件写入后、向用户交付前，把本轮清单保存为 `archive-manifest.json` 并执行 `python <Skill目录>/scripts/archive_history.py record <清单路径>`。样本字段用实际内容 ID 或规范链接，`file` 和 `report` 用运行目录下的相对路径。重复执行同一清单可安全返回已登记状态。启用共享时按共享流程给本地登记命令加上 `--samples-only`。工具发现方向重复时，沿用已有 ID 并核实是否需要写入旧方向更新，修改报告和清单后再登记。登记失败时保留本地清单和文件，并在交付时说明索引待更新。

```json
{
  "run_id": "20261207T023000Z-1234abcd",
  "as_of": "2026-12-07T10:30:00+08:00",
  "directory": "/absolute/path/to/run",
  "report": "report.html",
  "samples": [
    {
      "platform": "Reddit",
      "id": "example123",
      "url": "https://www.reddit.com/comments/example123/",
      "file": "discovery-normalized.jsonl"
    }
  ],
  "directions": [
    {
      "id": "nail-polish-cap-opener",
      "kind": "new",
      "scenario": "居家美甲",
      "task": "打开细小的指甲油瓶盖",
      "obstacle": "瓶盖太窄且容易打滑",
      "form": "指甲油瓶盖防滑助拧套",
      "aliases": ["nail polish cap grip"]
    }
  ]
}
```

旧方向有实质更新时沿用原 ID 和四项定义，改填 `"kind": "update"`，在 `reason` 写明变化，并可补充别名。仅完成采集、没有交付方向时，`directions` 填空数组。尚无报告可省略 `report`。登记旧档时用有辨识度且稳定的运行 ID，并按报告时间从早到晚登记。跨期保存的方向需按各期实际交付状态填写，待观察方向留在原始候选清单。

## 两库字段与跨期改判

真实需求库与产品机会库由同一份逐期决策记录生成，台账为准，CSV 可重新生成。

- 真实需求（按问题）：`problem_id`、`scenario`、`task`、`obstacle`、`need_status`、`decision`、`intervention`、`test`、`evidence[]`、`origin`、历史关系、评论独有标记、`forms` 计数、两票与裁决人。需求是否真实与小件能否可补证分开存。
- 产品机会（按形态）：`form_id` 关联唯一问题，整件或配件、使用条件、尺寸依据、作用、预期改善、商品匹配、剩余约束、`opportunity_status`、`market_due`、`market_status`、代表 ASIN、可购状态、销量口径与周期、受限原因和下一项检查。
- 跨期变更：每次写入 `run_id`、问题与形态编号、旧状态、新状态、变更日期、理由、证据编号和可选 `direction_id`。拆分与合并留映射，历史截止点可还原。

登记台账放在本地 `catalog-registry`：同一运行登记两次不新增，不同内容拒绝覆盖；改判后仍能回查改判前的状态。
