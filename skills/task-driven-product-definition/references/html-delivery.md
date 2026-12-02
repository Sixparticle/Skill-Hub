# HTML 报告交付

两种模式的最终报告都是一份**单文件、可离线打开**的 HTML。本文件只规定载体与呈现，不改变模板的章节结构与字段。

## 1. 落盘与命名

- 路径：`runs/<主题>-<YYYY-MM-DD>/report.html`。用户指定路径或文件名时以用户为准。
- 同目录保留过程件：`evidence.json`、原始取数、图片。HTML 不得引用目录外的相对路径。
- 不依赖网络：字体用系统字体栈，图表用内联 SVG 或内联 canvas 脚本，不引 CDN、外链图片、外链 CSS/JS。
- 单文件交付。若用户需要分享，另存一份 PDF（浏览器打印即可），不额外维护第二套版式。

## 2. 章节顺序

严格按当前模式的模板排：

- 机会地图：一屏结论 → 需求解构与场景地图 → （可选）痛点判定 → 邻接候选 → 相对确定性排序 → 优先方向验证卡 → Amazon 进入初筛 → 暂缓方向与验证顺序 → 附录（证据台账、口径与局限）
- 产品定义：一屏决定 → 需求定义 → 证据与反证 → 概念比较 → 领先概念与验证（概念卡）→ 附录

模板里的表在 HTML 中**保留全部列**，不为了好看删列或合并列。列太多时让容器横向滚动，不要改表结构。

## 3. 逻辑性硬要求

1. **一屏结论必须在首屏可见**，不滚动就能读完；控制在 200 字以内 + 最多 3 条要点。
2. 判断与证据编号在同一行可见（形如 `E14`），不靠脚注跳转。证据台账放附录，用 `<details>` 折叠，展开后与正文编号一一对应。
3. 事实性质用固定标签区分，全篇只用这五种：`已核实` `用户自述` `间接` `推断` `证据缺口`。不要临时造词。
4. 排序表必须带「最强反例和升降位条件」列，且每条都要有具体触发条件，不能写「视情况而定」。
5. 口径与局限单独成节，写明数据月份、评论覆盖区间、样本量、估算口径。

## 4. 版式规范

| 项 | 规定 |
|---|---|
| 正文宽度 | `max-width: 880px` 居中，两侧留白 ≥24px |
| 正文 | 16px / 行高 1.65；小字不小于 13px |
| 表格 | 13–14px，行高 1.5，单元格内边距 8–10px，表头不折行 |
| 标题层级 | h1 26px / h2 20px / h3 16px，weight 600 与 500 两级 |
| 颜色 | 一套中性色（底、字、次要字、线、浅底）＋**一个**强调色；语义色只用于「硬伤／反例」标记 |
| 对齐 | 文字左对齐；数量、金额、百分比右对齐，单位写在同列 |
| 长表 | 外层容器 `overflow-x:auto`，表头 `position:sticky; top:0` |
| 主题 | 跟随 `prefers-color-scheme`，同时支持 `body[data-theme="dark"]` 手动覆盖；不写死浅色背景 |
| 打印 | `@media print` 去掉阴影与圆角、表头重复、避免表格跨页断行 |

## 5. 起手骨架

复制后替换内容，不要重写结构。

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
.lede{border-left:3px solid var(--accent);background:var(--fill);padding:18px 20px;border-radius:0 8px 8px 0}
.lede strong{font-weight:600}
.wrap{overflow-x:auto;margin:12px 0 28px}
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

<section>
<h2>1. 一屏结论</h2>
<div class="lede">本轮要决定的事 + 三条结论，200 字内。</div>
</section>

<section>
<h2>2. 需求解构与场景地图</h2>
<div class="wrap"><table>…</table></div>
</section>

<details>
<summary>附录 · 证据台账（E01–E35）</summary>
<div class="wrap"><table>…</table></div>
</details>
</main>
</body>
</html>
```

## 6. 图表

- 优先用内联 SVG：坐标系自己算，`viewBox` 固定宽度、`width="100%"`。
- 只在必须表达流程或结构时画图；能一张表说清的不配图。
- 图不超过 2 张，每张只讲一件事，图下写一句结论而不是图例。
- 内联 SVG 的 `fill` / `stroke` 直接写 `var(--fg)`、`var(--line)`、`var(--accent)`，跟随深浅色。
- 箭头统一用一份 `<marker>`，marker 内的 path 写 `stroke="context-stroke"`（不要写 `currentColor`，`<defs>` 里的 marker 继承不到引用元素的颜色，箭头会变黑）。
- 文字不要小于 12px，不要在 SVG 里旋转文字。

## 7. 交付前自检

- [ ] 首屏不滚动能看到一屏结论
- [ ] 1440 / 1024 / 390 三个宽度下无溢出；窄屏表格可横向滚动
- [ ] 深色模式与浅色模式各看一眼，没有黑字压深底
- [ ] 无外链资源，断网可完整打开
- [ ] 证据编号与附录台账逐条对得上，无孤儿编号、无重号
- [ ] 模板要求的章节一个不缺，顺序未变
- [ ] 表内数字与正文表述一致，单位齐全
- [ ] 口径与局限已写明数据月份、覆盖区间、样本量
- [ ] 没有 `TODO`、`XXX`、示例占位文本残留
