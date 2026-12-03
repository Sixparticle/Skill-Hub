# HTML 报告交付

两种模式的最终报告都是一份**单文件、可离线打开**的 HTML。本文件只规定载体与呈现，不改变模板的章节结构与字段。

## 1. 落盘与命名

- 路径：`runs/<主题>-<YYYY-MM-DD>/report.html`。用户指定路径或文件名时以用户为准。
- 同目录保留过程件：`evidence.json`、原始取数、图片。HTML 不得引用目录外的相对路径。
- 资源随 HTML 一起交付。使用系统字体、内联 CSS/JS、内联图表与 `data:` 内嵌图片。图源和证据可链接到外部页面，阅读报告无需联网。
- 单文件交付。若用户需要分享，另存一份 PDF（浏览器打印即可），不额外维护第二套版式。

## 2. 章节顺序

严格按当前模式的模板排：

- 机会地图：一屏结论 → 需求解构与场景地图（含逐痛点取证、现有解法及 Amazon 销量） → 邻接候选 → 相对确定性排序 → 优先方向验证卡 → Amazon 进入初筛 → 暂缓方向与验证顺序 → 附录（证据台账、口径与局限）
- 产品定义：一屏决定 → 需求定义（含逐痛点取证） → 证据与反证（含逐痛点现有解法及 Amazon 销量） → 概念比较 → 领先概念与验证（概念卡）→ 附录

模板里的表在 HTML 中**保留全部列**并默认展示主要对照。长表可横向滚动，或在手机上按行堆叠。证据台账和备选卡片可按需展开。

## 3. 逻辑性硬要求

1. **一屏结论必须在首屏可见**，控制在 200 字以内加最多 3 条要点。用本轮的实际决定作为全页最醒目的标题。紧接研究对象和场景，从报告里提取会改变决定的最强反例、最小验证动作和推进／退出门槛。量化门槛标明是试验条件。缺少数字时可写可观察的改变，沿用台账证据编号。
2. 判断与证据编号在同一行可见（形如 `E14`），不靠脚注跳转。证据台账放附录，用 `<details>` 折叠，展开后与正文编号一一对应。
3. 事实性质用固定标签区分，全篇只用这五种：`已核实` `用户自述` `间接` `推断` `证据缺口`。不要临时造词。
4. 排序表必须带「最强反例和升降位条件」列，且每条都要有具体触发条件，不能写「视情况而定」。
5. 口径与局限单独成节，写明数据月份、评论覆盖区间、样本量、估算口径。

## 4. 阅读层级与版式

- 首屏的主入口直达首选方向的验证卡或概念卡，次入口可到优先顺位或概念比较。目录链接可放在决定之后。
- 需求解构与场景地图采用「短案例开头 + 完整对照表」。选 2–3 条最能影响判断的经历，交代用户做了什么、卡在哪里或付出了什么，并在各案例旁附证据编号。有可比反例时放进开头一起读。样本不足时按现有记录写，随后直接展示含全部字段的表格。
- 首选方向的卡片默认可见。后续候选可按需展开，按锚点跳到卡片时直接打开对应内容。首选验证卡最醒目的内容应是待比较的动作、通过条件和改判条件。Amazon 初筛先写能影响进入判断的发现，再呈现数字表。
- 比较章节先用短句给出顺位或取舍，随后展示完整对照表。打印时应能阅读完整表格和验证卡。

| 项 | 规定 |
|---|---|
| 正文宽度 | `max-width: 880px` 居中，两侧留白 ≥24px |
| 正文 | 16px / 行高 1.65；小字不小于 13px |
| 表格 | 13–14px，行高约 1.5，单元格内边距 8–12px。长表头可自然换行，避免覆盖相邻列 |
| 标题层级 | 报告名 h1 22–26px，首屏决定标题 27–42px，正文 h2 20px / h3 16px |
| 颜色 | 一套中性色（底、字、次要字、线、浅底）＋**一个**强调色；语义色只用于「硬伤／反例」标记 |
| 对齐 | 文字左对齐；数量、金额、百分比右对齐，单位写在同列 |
| 长表 | 保留横向滚动，或在窄屏按同一张表逐行堆叠。核对重点字段无需横滑可读，且表头和各行字段仍能对应 |
| 主题 | 跟随 `prefers-color-scheme`，同时支持 `body[data-theme="dark"]` 手动覆盖；不写死浅色背景 |
| 打印 | `@media print` 去掉阴影与圆角、表头重复、避免表格跨页断行 |

### 章内重点

生成每章时，先找出读者据以采取行动的字段，再选择表格或卡片的视觉焦点。按研究决定采用下面的默认重点。

| 章节或材料 | 优先呈现 |
|---|---|
| 机会地图 · 需求解构与场景地图 | 「现用方案、卡点和已付代价」是主列。给足宽度，在单元格内以短标签拆开三项。实际下单、调位、返工、替换或放弃用较强字重。只有来源支持时才写已付代价 |
| 机会地图 · 邻接候选 | 独立购买或再次使用理由，连同最强替代品阅读 |
| 机会地图 · 相对确定性排序 | 最强反例和升降位条件。反例为既有依据，改判门槛是试验条件，分行表述 |
| 两种模式 · 验证卡或概念卡 | 最小验证、任务验收或停止条件选一项为主，突出要观察的动作和推进门槛 |
| 产品定义 · 证据与反证、概念比较 | 同条件替代品是否补齐缺口、会改变 GO／NARROW／HOLD／KILL 的反证或差异 |
| Amazon 进入初筛 | 少量决定进入判断的行或指标。大词或高数值只有在与目标任务可比时才强调 |
| 证据台账 | 来源、编号和范围易扫读即可 |

- 桌面端主要用列宽、留白、分组和字重引导阅读。主列可用低对比浅底，减少贯穿整列的高饱和色块和重边线。表内用短标签拆开「现用方案」「卡点」「已付代价」，优先加重已经发生的动作或后果。
- 窄屏先看到行名和重点字段。需要堆叠时复用原表格的单元格和证据编号，保留表格、行、表头与单元格语义。上下文字段使用可见的短标签。横滑对比时也要检查重点字段是否一开始就能读到。
- 高亮对象随章内任务而变。每张主表通常用一个视觉重点，靠留白和轻分隔线承载其他字段。价格、评论数量等数字维持原口径，颜色不会代替文字说明。

## 5. 起手骨架

按当前模式在正文加入逐痛点取证表和对应的解法及销量表，再沿用其他章节顺序和表格字段。首屏样式中的标题与条目应填写当次研究的决定、实际反例和试验条件。

```html
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>报告标题</title>
<style>
:root{--bg:#fff;--fg:#1f2328;--muted:#5b636e;--line:#e3e6ea;--fill:#f6f7f9;--accent:#185fa5;--warn:#a32d2d}
body[data-theme="dark"]{--bg:#15181c;--fg:#e8eaed;--muted:#9aa3ad;--line:#2b3037;--fill:#1c2025;--accent:#85b7eb;--warn:#f09595}
@media (prefers-color-scheme:dark){body:not([data-theme="light"]){--bg:#15181c;--fg:#e8eaed;--muted:#9aa3ad;--line:#2b3037;--fill:#1c2025;--accent:#85b7eb;--warn:#f09595}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:880px;margin:0 auto;padding:56px 24px 96px}
h1{font-size:26px;font-weight:600;line-height:1.3;margin:0 0 8px}
h2{font-size:20px;font-weight:600;margin:48px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
h3{font-size:16px;font-weight:500;margin:28px 0 8px}
p,li{color:var(--fg)}
.meta{color:var(--muted);font-size:13px;margin:0 0 32px}
.lede{margin-top:18px;padding:20px 24px;border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:10px;background:var(--fill)}
.lede h2{margin:0;font-size:clamp(27px,5vw,42px);line-height:1.17;padding:0;border:0}
.lede p{margin:8px 0}
.decision-criteria{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin:14px 0 0;padding:12px 0 0;border-top:1px solid var(--line)}
.decision-criteria dt{font-size:14px;font-weight:600;color:var(--muted)}
.decision-criteria dd{margin:4px 0 0}
.challenge dt{color:var(--warn)}
.actions{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;margin-top:14px}
.primary-link{display:inline-flex;padding:6px 12px;border:2px solid var(--accent);border-radius:6px;font-weight:600;color:var(--accent)}
@media(max-width:560px){main{padding-top:20px}.lede{padding:14px}.decision-criteria{grid-template-columns:1fr;gap:8px}}
.wrap{overflow-x:auto;margin:12px 0 28px}
.focus-table{border:1px solid var(--line);border-radius:10px}
.focus-table th,.focus-table td{border-width:0 0 1px;padding:11px}
.focus-table .focus-cell{background:color-mix(in srgb,var(--accent) 2.5%,var(--bg))}
.focus-table thead .focus-cell{background:var(--fill);font-weight:700}
.focus-table thead th{white-space:normal}
.focus-points{margin:0}
.focus-points>div{display:grid;grid-template-columns:4em minmax(0,1fr);gap:7px;margin-bottom:5px}
.focus-points dt{color:var(--muted);font-weight:600}
.focus-points dd{margin:0}
.focus-points>div:last-child dd{font-weight:600}
.case-grid,.product-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:14px 0}
.case-grid article{border-top:1px solid var(--line);padding-top:8px}
.case-grid h3,.case-grid p{margin:0 0 5px}
.product{margin:0;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.product img{display:block;width:100%;aspect-ratio:1.7;object-fit:contain;background:#fff}
.product figcaption{padding:8px 10px;font-size:13px}
@media(max-width:640px){.case-grid,.product-grid{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:13.5px;line-height:1.5}
th,td{border:1px solid var(--line);padding:9px 10px;vertical-align:top;text-align:left}
thead th{background:var(--fill);font-weight:600;white-space:nowrap;position:sticky;top:0}
tbody tr:nth-child(even){background:var(--fill)}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.ev{display:inline-block;font:11px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace;color:var(--accent);border:1px solid var(--line);border-radius:4px;padding:0 4px;margin-left:2px;white-space:nowrap}
.tag{display:inline-block;font-size:12px;padding:0 6px;border-radius:4px;border:1px solid var(--line);color:var(--muted)}
.tag.hard{color:var(--warn);border-color:var(--warn)}
details{margin:16px 0;border:1px solid var(--line);border-radius:8px;padding:0 16px}
summary{cursor:pointer;padding:12px 0;font-weight:500}
hr{border:0;border-top:1px solid var(--line);margin:40px 0}
@media print{body{background:#fff;color:#000}main{max-width:none;padding:0}.wrap{overflow:visible}details{break-inside:auto}details[open] summary{border-bottom:1px solid #ccc}}
</style>
</head>
<body>
<main>
<h1>标题</h1>
<p class="meta">模式 · 市场 · 取证日期 · 关键口径</p>

<section id="decision" class="lede">
<h2>填写本轮的实际决定</h2>
<p>填写重点用户和场景，把证据编号放在对应判断旁。</p>
<dl class="decision-criteria">
<div class="challenge"><dt>最强反例</dt><dd>填写最强替代方案或最可能改判的依据。</dd></div>
<div><dt>推进条件</dt><dd>填写同条件验证的观察指标和继续投入门槛。</dd></div>
</dl>
<nav class="actions" aria-label="决定相关内容">
<a class="primary-link" href="#lead-test">查看首选方案</a>
<a href="#comparison">查看方向比较</a>
</nav>
</section>

<section>
<h2>2. 需求解构与场景地图</h2>
<div class="case-grid">
<article><h3>填写实际付出代价的场景</h3><p>简述既有做法和已发生的结果，附证据编号。</p></article>
<article><h3>填写真正可比的反例</h3><p>简述现成方案在什么条件下已经够用，附证据编号。</p></article>
</div>
<div class="wrap focus-table" tabindex="0" role="region" aria-label="需求解构与场景地图">
<table>
<colgroup><col style="width:15%"><col style="width:11%"><col style="width:16%"><col style="width:15%"><col style="width:35%"><col style="width:8%"></colgroup>
<thead><tr>
<th scope="col">场景与触发</th><th scope="col">用户、付费者</th>
<th scope="col">要完成的动作和结果</th><th scope="col">使用约束与持续性</th>
<th scope="col" class="focus-cell">现用方案、卡点和已付代价</th><th scope="col">证据编号</th>
</tr></thead>
<tbody><tr>
<th scope="row">填写场景</th><td>填写用户</td><td>填写动作</td><td>填写约束</td>
<td class="focus-cell"><dl class="focus-points">
<div><dt>现用方案</dt><dd>填写可追溯的既有做法。</dd></div>
<div><dt>卡点</dt><dd>填写何时、何处受阻。</dd></div>
<div><dt>已付代价</dt><dd>填写发生过的结果或行动。</dd></div>
</dl></td><td>填写证据编号</td>
</tr></tbody>
</table>
</div>
</section>

<section id="comparison">
<h2>按模式填写排序或概念比较章节</h2>
<p>在完整对照表之前给出顺位或取舍。</p>
</section>

<section id="lead-test">
<h2>按模式填写验证卡或概念卡章节</h2>
<div class="product-grid">
<figure class="product">
<img src="data:image/webp;base64,…" alt="填写有辨识价值的产品形态">
<figcaption><strong>填写品牌与型号</strong> · 说明在本次验证中对照什么。<a href="…">图源</a></figcaption>
</figure>
</div>
</section>

<details>
<summary>附录 · 证据台账（E01–E35）</summary>
<div class="wrap"><table>…</table></div>
</details>
</main>
</body>
</html>
```

## 6. 产品图与图表

- 当照片能帮助辨认安装位置、结构或对照差异时，给关键实物附图。使用能核对到型号和变体的品牌、零售商或商品页照片，保留正确的比例。无法确认型号时用文字描述。
- 产品图放在对应的验证卡或概念卡旁。图注明确品牌、型号、它在本轮对照的用途和图源。内嵌优化后的图片原样可离线看，图片应有简洁的替代文字。
- 优先用内联 SVG：坐标系自己算，`viewBox` 固定宽度、`width="100%"`。
- 只在必须表达流程或结构时画图；能一张表说清的不配图。
- 数据图一般不超过 2 张，每张讲一件事，图下注明主要读法。产品照片按对照需要选用。
- 内联 SVG 的 `fill` / `stroke` 直接写 `var(--fg)`、`var(--line)`、`var(--accent)`，跟随深浅色。
- 箭头统一用一份 `<marker>`，marker 内的 path 写 `stroke="context-stroke"`（不要写 `currentColor`，`<defs>` 里的 marker 继承不到引用元素的颜色，箭头会变黑）。
- 文字不要小于 12px，不要在 SVG 里旋转文字。

## 7. 交付前自检

- [ ] 390px 窄屏不滚动就能看到首屏决定、最强反例、推进门槛和首选入口
- [ ] 顺位或概念取舍可在完整表之前扫读，首选卡默认可读，折叠内容可展开，页内入口能直接跳到目标
- [ ] 在 1440px 和 390px 打开场景地图与排序或概念比较。案例和证据可直读，主要表格默认可见，重点字段容易定位，原表头和证据仍能逐项对应
- [ ] 往各验证方案旁查看图片是否帮助比较，核对产品型号、图注、图源和离线加载
- [ ] 1440 / 1024 / 390 三个宽度下无溢出；窄屏表格可横向滚动
- [ ] 深色模式与浅色模式各看一眼，没有黑字压深底
- [ ] 无外链资源，断网可完整打开
- [ ] 证据编号与附录台账逐条对得上，无孤儿编号、无重号
- [ ] 模板要求的章节一个不缺，顺序未变
- [ ] 两张逐痛点表均在正文，痛点编号可对应，销量缺口和未统计的共鸣已标明
- [ ] 表内数字与正文表述一致，单位齐全
- [ ] 口径与局限已写明数据月份、覆盖区间、样本量
- [ ] 没有 `TODO`、`XXX`、示例占位文本残留
