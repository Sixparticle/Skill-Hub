# HTML 报告数据

将已经核对的结果保存为 UTF-8 JSON。报告生成器使用 Python 3.9 及以上的标准库，读取本地数据和素材。由采集步骤决定数据口径，再由生成器比对商品和卖家 ID、地区和链接，并填写模板。

| 字段 | 内容 |
| --- | --- |
| title、market、snapshot、mode | 必填。标题、目标市场代码、主快照日期或带时区的时间、入口 discovery 或 video。可加 lead 摘要和 run_label 来源标签，例如「实测快照复验」。 |
| video | 必填对象。用 id、url、account 标识视频。published_at、age_days、duration_seconds、detail_snapshot 记录时间与快照。metrics 可含 views、likes、comments、shares、saves。summary、caption_status、evidence_note 说明内容与依据。moments 各项可含 time_seconds、description、source、image。 |
| selection | summary 交代时间窗、范围与入口。keywords 为搜索词数组。steps 为包含 label 与 count 的筛选各阶段。cohort、cohort_size、target_rank、threshold_percent 交代同组口径与名次。rows 每项有 id，可加 rank、label、url、age_days、views。note 交代快照和缺失数据。指定视频而未建样本时仅提供 summary。 |
| anchor | 视频中选中的挂车。放 name、product_id、seller_id。缺少有效挂车时用 null 或省略。 |
| product 与 seller | product 包含 id、seller_id、market、name、url，可带 price、public_sold、detail_snapshot。seller 包含 id、market、name、url，可带 account、identity、relationship。market 来自核对过的销售和店铺证据，统一用大写市场代码。 |
| verification | note 说明核对路径或缺口。anchor_checks 用于首个来源没读到时记录实查结果，按首查、复查的顺序填入。candidates 各项有 name、url、reason，可带 seller_name、seller_url。other_anchors 记录同视频其余挂车的 name、product_id、seller_id，可带 product_url、seller_url 和 note。 |
| store | 归属核对后的市场 market 和 seller_id。displayed_total、returned_count、sample_size、has_more 可分别记录店铺显示数、去重返回数、分析数和分页状态。summary、sort_note、note 交代结论、口径和覆盖。categories 各项有 name，可带 items、public_sold、share。rows 各项有 rank、id、name、url，可带 category、public_sold、description、image、image_alt。已补全的热卖表按榜单顺序写入。 |
| coverage | scope 总结覆盖。notes 为文本数组，sources 各项有 label、url，costs 各项有 label、calls、billed_calls、usd。快照与补采分别列费用。 |

ID 使用十进制字符串，已观察到的计数使用整数，缺失标量用 null 或省略。保留有效的零值。价格、品类占比和美元花费可以用字符串保留币种、范围、精度及约数说明。列表为空时用空数组或省略。

报告根据挂车与详情的商品 ID、卖家 ID 和市场一致性生成状态。核验对象的 URL 如果提供，使用能核对末段 ID 的 TikTok 直链。商品路径用 /shop/pdp/ 或 /{市场}/pdp/，店铺路径用 /shop/store/ 或 /{市场}/store/。若链接带市场路径，需与报告市场一致。卖家待核实时，报告保留候选与内容拆解，店铺章节显示待补证据。榜单按商品 ID 高亮挂车款。

每条 anchor_checks 记录实际来源 provider（例如 tikhub、scrapecreators、tiktok）、显示名称 source、已核对的 video_id（未知时填 null）、checked_at 及 note。市场字段 market 只在核对了购物视图市场时填写。url 可指向来源或原视频。result、anchors 可采用解析脚本的诊断值。检查到商品链接时，用 found 并附观察到的商品 ID 和可用卖家 ID。选定主商品以后，将复查证据里的 ID 填入 anchor 继续核验。

只有完整加载的目标市场原生购物视图可以填写 product_visible 或 verified_absent，分别代表看到具体商品卡但尚未读到具体 ID、直接核对无商品挂载。附检查时间与观察依据。供应商的空结果用 empty 或 field_missing 记录。

图片使用与 JSON 同目录或其子目录下的 JPEG、PNG、WebP 文件。image 填相对路径，生成器将图片嵌入 HTML。媒体缺失时省略 image 并补充来源和缺失说明。

从 Skill 目录运行下方命令。

~~~powershell
python -B scripts/render_report.py research-data.json TikTok-Shop-研究报告.html
~~~
