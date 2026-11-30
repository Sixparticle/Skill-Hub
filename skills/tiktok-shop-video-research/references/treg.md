# Treg 接口与数据说明

通过已连接的 Treg 使用接口。先用任务词调用 catalog_search，再对选中的接口调用 catalog_get 核对参数、价格和可用地区。按当次返回的规范使用 call，通常传入 endpoint_id 和 params。Treg 在服务端附加凭据。单次超过 0.01 美元的调用按连接器要求提前告知价格。

以下接口来自实测流程和同日的跨来源复查，已用 Treg 目录核对。供应商字段和价格以当次目录与响应为准。

| 用途 | Treg endpoint_id | 参数 | 提取重点 |
| --- | --- | --- | --- |
| 搜公开带货视频 | tikhub.tiktok.search.videos | keyword、count、region。可带 offset、sort_type 或 publish_time | 常见为 body.data.aweme_list，必要时核对 search_item_list。保留 aweme_id、发布时间、视频地区、账号、播放和有效挂车。站点和时间窗在本地再次核对。 |
| 复查单条视频 | tikhub.x.tiktok-app-v3-fetch-one-video | aweme_id（字符串） | body.data.aweme_detail 下的 author、create_time、region、statistics、desc、video、anchors。公开可播放地址通常在 video.play_addr 或 video.play_addr_h264 的 url_list。 |
| 换供应商核对单条视频 | scrapecreators.tiktok.video.detail | url 为原视频直链。仅查详情时用 get_transcript=false | body.aweme_detail 下的 aweme_id、anchors、shop_product_url。只有与请求视频 ID 一致的详情用于核对。 |
| 查原生字幕 | scrapecreators.x.v1-tiktok-video-transcript | url。按需带 language，use_ai_as_fallback 传字符串 "false" | 区分接口失败、返回空值和有字幕。记录字幕及时间段。字幕为空时切换到关键帧、画面文字和文案。 |
| 查商品、卖家及销售地区 | scrapecreators.x.v1-tiktok-product | url、region。可使用 https://www.tiktok.com/shop/pdp/{product_id} | 读 sale_region、product_info.product_id、product_info.seller_id、product_info.product_base、shop_info。价格、累计已售和主图见商品数据。当 shop_identity_label 明示官方身份时记录标签。 |
| 查店铺热卖目录 | scrapecreators.x.v1-tiktok-shop-products | url、region、sort_by="top"。后续页传上一页的 cursor | 读 shopInfo、products、has_more、cursor。保留每行 product_id、title、image、sold_info.sold_count、seo_url.canonical_url 和返回顺序。核对 shopInfo 的 seller_id 和 region。 |
| 按卖家 ID 复查目录 | tikhub.x.tiktok-shop-web-fetch-seller-products-list-v2 | seller_id（字符串）、region。续页传回原样的 searchParams | 常见路径为 body.data.data.component_data。读 products、total_product_count、has_more 和 next_search_param。商品 ID 通常在 products[].product.product_id。按需抽查商品 ID 和顺序。 |

上表的 body 指 Treg 调用返回中承载供应商数据的字段。有的应用界面会直接展示供应商数据，从 data 或产品字段开始读取即可。非美区需要核对该接口的当前覆盖，并用商品详情返回的销售地区验证。

### 跨来源复查

主查 TikHub 视频详情，备用查 ScrapeCreators 单视频详情。若先拿到 ScrapeCreators 响应，可用 TikHub 复查。提交同一条视频的数字 ID 或含该 ID 的原视频链接，核对各自返回的 aweme_id。使用路由接口时，使用实际响应的供应商身份判断是否换了来源。两个详情接口的 region 是视频侧字段。另行核对买家购物市场和商品详情的 sale_region。

分别检查 anchors 及所返回的本视频具体商品链接。ScrapeCreators 的 anchors[].extra 可直接是数组，数组各项的 extra 仍可能是 JSON 字符串。在已核对视频的 shop_product_url 中读到合法商品详情地址时，可以提取商品 ID。卖家 ID 仍以明确返回的挂车记录为准。接口响应保留时间、结果和采集来源。

用原始响应运行解析脚本的诊断模式，分别得到两路的实际视频 ID、结果与商品列表。

~~~powershell
python scripts/parse_anchors.py primary.json --video-id 7713362060217683214
python scripts/parse_anchors.py alternate.json --video-id 7713362060217683214
~~~

两路只有空值或没有具体商品时，能访问目标市场购物视图的情况下再打开原视频。确认页面已加载视频及购物控件，并记录目标市场、时间和看到的内容。登录提示、空白页、地区未知、权限或库存限制都只能支持暂时无法确认。文案提及购物车、anchors_extras 的电商标志、店铺和橱窗入口用于记录线索。挂车结论以具体商品链接或直接核验的购物视图为依据。

### 店铺链接和续页

ScrapeCreators 的店铺目录前校验接受 tiktok.com/shop/store/ 格式。若商品详情的公开店铺地址是 https://shop.tiktok.com/us/store/{slug}/{seller_id}，保留它作为报告链接，目录查询传 https://www.tiktok.com/shop/store/{slug}/{seller_id} 并显式指定 region。保留同一个 slug 与卖家 ID。Osito 复验中，公开店铺链接直传得到 400，转换后美区首屏返回 20 款。如果该格式也无法取得目录，可按卖家 ID 复查，并注明实际取得的排序与覆盖。

分页时沿用原市场及排序。ScrapeCreators 用 cursor，TikHub 卖家目录 v2 用 searchParams 接收上页 next_search_param。记录实际收到的行数和去重后的商品数。达到目标取样数、供应商明确无下一页或游标无效时，注明停止位置。图片优先复用详情或目录已返回的地址。

### 长 ID 解析

TikHub 详情可能把外层 anchors[].extra 编码为 JSON 数组字符串，每项的 extra 又是一个 JSON 对象字符串。Osito 实测的 product_id 和 seller_id 在内层以 JSON 整数出现。应把尚未解析的原文交给 Python，使用精确整数或在解码时转成字符串。若运行环境已经把原值舍入，重新获取包含原始 ID 文本的响应。

将原样的视频详情 JSON 交给随附的 [挂车解析脚本](../scripts/parse_anchors.py)。脚本接受 Treg 的 body 包装、TikHub 或 ScrapeCreators 详情响应以及 aweme_detail 对象。默认输出找到的商品挂车。空数组表示输入里没有读到有效商品挂车。

~~~powershell
python scripts/parse_anchors.py video-detail.json
~~~

商品与店铺链接分别核对商品 ID 和卖家 ID。销售地区使用详情中的 sale_region 或有依据的地区字段。购物挂车标题和商品图用于辅助人工看款式。卖家关联账号使用店铺的 creator_name 等有明确含义的字段。

### 重试和记录

对可能需要重试的调用先提供 idempotency_key。发送后未收到结果时，对完全相同的请求沿用原 key。参数变更、新快照或新页使用新 key。遇到供应商已返回的具体错误时，先按错误信息修正参数或换可用的接口。缓存或重放标记与实际 cost_usd 分开记录。

记录每次查询的 endpoint_id、站点、抓取时间、call_id、是否重放、实际 cost_usd、分页位置和结果覆盖。报告汇总实际调用数、计费数与费用，分开列示历史记录和本次补采。累计已售使用明确的数值字段，文字缩写保留为近似值。店铺总销量、商品累计已售量和视频订单分别记录。

[Treg TikTok 接口目录](https://treg.to/catalog/tiktok) · [TikHub TikTok API](https://tikhub.io/tiktok-api) · [ScrapeCreators 视频详情](https://docs.scrapecreators.com/v2/tiktok/video/) · [ScrapeCreators 原生字幕](https://docs.scrapecreators.com/v1/tiktok/video/transcript/) · [ScrapeCreators 店铺目录](https://docs.scrapecreators.com/v1/tiktok/shop/products/) · [TikTok Shop 短视频商品链接](https://seller-us.tiktok.com/university/essay?knowledge_id=5804034343962411)
