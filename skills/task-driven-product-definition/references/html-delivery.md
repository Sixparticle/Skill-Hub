# HTML 报告交付

两种模式的最终报告默认是一份**单文件、可离线打开**的 HTML。本文件只规定载体与呈现，不改变模板的章节结构与字段。

## 1. 落盘与命名

- 路径：`runs/<主题>-<YYYY-MM-DD>/report.html`。用户指定路径或文件名时以用户为准。
- 同目录保留过程件：`evidence.json`、原始取数、图片。HTML 不得引用目录外的相对路径。
- 资源随 HTML 一起交付。使用系统字体、内联 CSS/JS、内联图表与 `data:` 内嵌图片。图源和证据可链接到外部页面，阅读报告无需联网。
- 单文件交付。若用户需要分享，另存一份 PDF（浏览器打印即可），不额外维护第二套版式。

## 2. 章节顺序

- 机会地图：一屏结论 → 逐痛点证据、现有解法与销量 → 邻接候选 → 相对确定性排序 → 优先方向验证卡 → 按需 Amazon 进入初筛 → 暂缓与验证顺序 → 附录。
- 产品定义：一屏决定 → 逐痛点需求与现有解法 → 证据与反证 → 概念比较 → 领先概念与验证 → 附录。

照模式模板保留字段。逐痛点内容用卡片或同区块表格呈现，用户无需跳到另一节才能找到该需求的商品月销量。研究过程、长表和证据台账可以折叠。每个核心痛点的代价和至少一个最相关解法或查询缺口在展开后直接可见。

## 3. 证据与导航

- 首屏用实际决定开头，给逐痛点内容的直接入口。用简洁文字指出最重要的反例和改判条件。深度取证、概念和经营分析放在相关痛点之后。
- 默认按本轮核定的独立亲历人数从多到少呈现痛点，同数沿用原顺序。人数代表采样覆盖。若有少数用户遭遇严重后果的线索，在正文靠前位置用一小段列出受限场景和已经观察到的后果，链接到相同痛点区块。编号只供回查，选品验证顺位另附理由。
- 判断和证据编号相邻。用「已核实／用户自述／间接／推断／证据缺口」标注性质。锚点可打开对应的折叠内容。已逛过的市场、评论覆盖、样本量、时间和销量口径放在附录，可从痛点或商品直达。
- 排序表保留「最强反例和升降位条件」。商品销量未知时显示状态，并允许查看查过的型号、渠道、关键词和范围。

## 4. 阅读层级与版式

用标题、留白和数字层级突出「这个痛点实际妨碍什么」和「相关商品卖了多少」。推荐用一套中性色和一个强调色，系统字体，正文约 16px。桌面商品可以并排，手机按项纵向展示。数量带月份与单位，缺失状态用可读文字。同一商品重复关联多个痛点时沿用同一销量口径。

### 逐痛点区块

每个进入报告的痛点都有一个完整区块，标题写具体卡点并保留稳定编号，如 `P07`。区块按以下顺序组织，单例也保留相同字段，细节深度随本轮决定调整。

1. **亲历和实际负担**。突出本轮核到的独立亲历人数和可观察后果，例如每次任务要重新定位多少次、是否降低完成质量或中断。旁边交代受限人群、场景、不可让步条件和样本覆盖。亲历原文、仅认同与亲历型共鸣、同一人的后续、救场动作及成本可以在区块内展开并直达来源。
2. **现有解法与商品销量**。把最强同条件方案放在容易看到的位置，保留部分缓解、绕开做法和有助判断的现用对照。对每项方案依次呈现商品或做法、解决程度、**能帮到哪一步、还剩什么问题、适用条件、对应证据**。效果、残余问题、适用条件和证据使用各自的标签或列。价格、在售渠道、ASIN、聚合口径和来源可用次级文字说明。
3. **商品名旁显示购买证据**。用易扫读的数字或明确的查询状态显示 Amazon 月销量。注明站点、自然月、估算件数及数据来源。组合中的各件商品分别展示，其销量含义限定到对应商品。销量查询范围、型号歧义或非商品方案的不适用状态可从该项直接展开。
4. **还会卡在哪里**。明确最受限人群使用最佳单品或组合后，哪一步已经达到最低要求，哪一步仍被阻断或待查。用最小可比对照或观察指标说明如何改判。对应商品销量、购买动机、效果和残余缺口各自写清证据。

默认展开有代表性的首项，并给多痛点报告快速定位入口。少数高后果情境可在前面单独链接，保持同一份证据记录。附录收录来源和长表，研究正文保持连续可读。保留打印版中应纳入的证据、对照和结论。

## 5. 起手骨架

以下骨架示范一个痛点及一个解法。成稿填入两种模式各自所需的章节与研究数据，增加来源区和更多痛点。商品效果、残余问题、适用条件和证据分别复用，避免形成一段难拆读的说明。

```html
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>需求研究报告</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#182923;--muted:#4f6259;--line:#d8e2dc;--fill:#edf5f0;--accent:#096450}
@media(prefers-color-scheme:dark){:root{--bg:#17231d;--fg:#e6f1ea;--muted:#b1c6ba;--line:#385144;--fill:#21372a;--accent:#91e0c2}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:24px clamp(16px,3vw,32px) 64px}
h1,h2,h3,h4,p{margin-block:0 .5rem}
h1,h2,h3{line-height:1.25}
a{color:var(--accent);text-underline-offset:3px;overflow-wrap:anywhere}
nav{display:flex;flex-wrap:wrap;gap:.5rem 1rem;margin-block:1rem}
summary{cursor:pointer;padding-block:.55rem;font-weight:650}
.pain,.solution{border:1px solid var(--line);border-radius:8px;padding:12px;margin-block:12px}
.metrics,.solutions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.metrics{background:var(--fill);padding:12px;margin-block:8px}
.metric,.sales{margin:0}
.metric strong,.sales strong{color:var(--accent);font-size:1.55rem;font-variant-numeric:tabular-nums}
.solution{min-width:0;margin:0}
.solution header{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.75rem}
.sales{text-align:right;overflow-wrap:anywhere}
small{color:var(--muted)}
dl{margin-block:.65rem}
dt{font-weight:650;color:var(--muted)}
dd{margin:0 0 .4rem}
:target{scroll-margin-top:12px}
@media(max-width:650px){.solutions{grid-template-columns:minmax(0,1fr)}}
@media print{.solution{break-inside:avoid}}
</style>
</head>
<body>
<main>
<header><h1>研究对象与任务</h1><p>写实际决定和会改判的条件。</p></header>
<nav aria-label="报告导航"><a href="#needs">痛点与销量</a><a href="#evidence">证据与查询</a></nav>
<section id="needs" aria-labelledby="needs-title">
<h2 id="needs-title">逐个痛点看证据</h2>
<p>交代本轮人数排序，并在发现严重单例时给出直达链接。</p>
<details class="pain" id="P07" open>
<summary>P07 · 写具体卡点</summary>
<div class="metrics">
<div><small>独立亲历</small><p class="metric"><strong>填人数</strong></p><small>写样本范围和受限人群。</small></div>
<div><small>实际负担</small><p class="metric"><strong>填可观察后果</strong></p><small>写场景、频率与最低要求。</small></div>
</div>
<details><summary>原始亲历、共鸣与同人后续</summary><p>分别记录共鸣、重复提及和救场行为。<a href="#E14">E14</a></p></details>
<h3>现有解法与销量</h3>
<div class="solutions">
<article class="solution" id="P07-product">
<header>
<div><small>写解决程度</small><h4>商品名称</h4><small>站点 · ASIN · 聚合口径</small></div>
<div class="sales"><small>写月销月份和估算口径</small><p><strong>填件数或状态</strong></p></div>
</header>
<dl>
<div><dt>能帮到哪一步</dt><dd>写改善的动作和实际证据。</dd></div>
<div><dt>还剩什么问题</dt><dd>写残余影响或待查项。</dd></div>
<div><dt>适用条件</dt><dd>写试用工况、配置或可替换条件。</dd></div>
<div><dt>证据</dt><dd><a href="#E14">E14</a></dd></div>
</dl>
<p><small>价格、渠道、销量来源或查询范围。</small></p>
</article>
</div>
<p><strong>还会卡在哪里</strong> 写同条件下的判断及最小改判证据。</p>
</details>
</section>
<details id="evidence"><summary>证据与查询</summary><p id="E14">填可回查来源、适用范围与结果。</p></details>
</main>
<script>
function revealHash(){
  const target=document.getElementById(location.hash.slice(1));
  if(!target)return;
  for(let node=target;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;
  requestAnimationFrame(()=>target.scrollIntoView({block:'start'}));
}
window.addEventListener('hashchange',revealHash);
window.addEventListener('load',revealHash);
</script>
</body>
</html>
```

## 6. 产品图与图表

- 当照片能帮助辨认安装位置、结构或对照差异时，给关键实物附图。使用能核对到型号和变体的品牌、零售商或商品页照片，保留正确的比例。无法确认型号时用文字描述。
- 产品图放在对应的逐痛点解法、验证卡或概念卡旁。图注明确品牌、型号、它在本轮对照的用途和图源。内嵌优化后的图片原样可离线看，图片应有简洁的替代文字。
- 优先用内联 SVG：坐标系自己算，`viewBox` 固定宽度、`width="100%"`。
- 只在必须表达流程或结构时画图；能一张表说清的不配图。
- 数据图一般不超过 2 张，每张讲一件事，图下注明主要读法。产品照片按对照需要选用。
- 内联 SVG 的 `fill` / `stroke` 直接写 `var(--fg)`、`var(--line)`、`var(--accent)`，跟随深浅色。
- 箭头统一用一份 `<marker>`，marker 内的 path 写 `stroke="context-stroke"`（不要写 `currentColor`，`<defs>` 里的 marker 继承不到引用元素的颜色，箭头会变黑）。
- 文字不要小于 12px，不要在 SVG 里旋转文字。

## 7. 交付前自检

- [ ] 进入正文后直接看到痛点亲历、可观察后果和相邻的商品月销量或未取得状态。主要链接能直达对应内容。
- [ ] 同一个痛点不用跨章节查现有解法和销量。每个商品的效果、残余、适用条件和证据均有单独字段。
- [ ] 人数与严重后果各可找到。默认浏览顺序有口径，重点少数案例有直达入口，选品顺位有独立理由。
- [ ] 能从受限人群追到最佳现售方案的实际结果、观察或推断性质及下一项改判证据。
- [ ] 1440 / 1024 / 390 三个宽度可读，深浅色可辨，展开后图和表可离线查看，手机端关键数字无需横滑。
- [ ] 月份、单位、ASIN 聚合口径、查询缺口和正文数字一致。证据编号可跳转并展开，章节字段齐全，无示例占位残留。
