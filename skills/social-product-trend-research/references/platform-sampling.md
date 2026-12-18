# 分平台采样策略

按[首轮广采与停止条件](collection.md#首轮广采与停止条件)规划各平台的入口和来源覆盖。每个入口先验第一页，记录实际窗口、排序、页深和取证用途。发现候选后按证据缺口选补证平台。覆盖表、检查线与停采条件见[覆盖验收](collection.md#覆盖验收)。各平台均按[同一热度标准](hotness.md)核算。

## 历史回查与日期复核

历史回查和当期采集共用覆盖表与检查线：每格先验证入口能否取回该日期段、发布时间是否可靠，再用该格的实际去重入窗量和独立来源数对照检查线。各平台的详细入口、日期复核与备用路径见下文对应平台小节。

| 平台 | 历史入口 | 日期复核 | 主要备用路径 |
|---|---|---|---|
| TikTok | 视频搜索、话题标签视频列表、创作者作品列表 | `video.detail` 的 `create_time`，换算到报告时区 | 标签页、垂直账号作品、Explore 大类、视频详情相关推荐 |
| Reddit | 社区近期列表与排序、帖子/评论关键词搜索、指定帖评论树 | 主帖与评论各自的 `created_utc`，按实际发表时间判窗 | 社区 `new` 列表、社区内搜索、外部搜索 `site:reddit.com`、候选帖评论树 |
| YouTube | 视频搜索（发布日期范围按目录核实）、频道长视频与 Shorts 列表 | `get-video-info` 的发布日期 | 已核实频道作品列表、相关视频、播放列表、可访问原页 |
| Facebook | 公开群组 `CHRONOLOGICAL` 翻页、公开主页帖子与 Reels、定向搜索 | 原帖发布时间；`RECENT_ACTIVITY`、`TOP_POSTS` 仅补查 | 公开主页帖子/Reels、群组内搜索、`justoneapi` 搜索、外部搜索 |

## TikTok

用于近期实物发现及已知形态的补证。优先筛真实使用、前后对比、临时做法和自制改造。播放、分享和评论帮助定位内容，观察可见的品牌合作、同素材及同一推广线索。采样限公开社媒视频及评论，TikTok Shop 商品、订单和销量数据在采样范围外。 [TikTok 趋势说明](https://ads.tiktok.com/resources/help/article/how-to-use-trends?lang=en) · [商业内容标识](https://support.tiktok.com/en/business-and-creator/creator-and-business-accounts/promoting-a-brand-product-or-service)

- **广采。** 可用 `tikhub.x.tiktok-web-fetch-explore-post` 试取「全部」及多个平台大类的 Explore 作品。用 `anyapi.tiktok.trending_hashtags` 按地区或行业找到新标签和创作者。话题名可用 `tikhub.tiktok.hashtag.detail` 的 `tag_name` 解析，再用 `tikhub.tiktok.hashtag.videos` 的 `challengeID` 查视频，按当次目录核实。沿样本发现的创作者用 `tikhub.x.tiktok-app-v3-fetch-user-post-videos` 取近期作品。也可用 `tikhub.tiktok.search.videos` 横搜求助、实操、失败和改造等通用表达。按实际作者分布检查来源集中度。若 Explore 重复度高或分页不可用，转向新作者、标签或其他查询。 [TikHub Explore](https://docs.tikhub.io/244469110e0)
- **校验与备用。** `tikhub.tiktok.search.videos` 历史实测的视频位于 `data.search_item_list[].aweme_info`，同层 `aweme_list` 可以为空。按实际正文层级抽验 `aweme_id`、`create_time` 和 `author.unique_id`。同一记录的 `author.follower_count` 及 `statistics.play_count`、`digg_count`、`comment_count`、`share_count` 按实际键读取。原值为 0 时保留 0，缺值留空。把字段来源随样本留档。若目录未提供 `fields` 或 `max_items`，先保存原始响应，再本地提取摘要。有视频 ID 可用 `tikhub.tiktok.video.detail` 核实作者、日期、互动及实物，搜索失效可转垂直账号近期作品或定位公开原页。
- **带货视频产品识别。** 先用标题、文案、标签或画面中可见的商品名识别产品形态。需要明确型号、规格或用法才能理解评论时，再查视频详情、相关画面或可用字幕（`scrapecreators.x.v1-tiktok-video-transcript`）。产品可识别的口播视频也可入样。
- **首轮评论抽样。** 从去重入窗的视频里抽样，**同时覆盖真实使用、求助、操作失败和改造四类内容**，不按单一用途抽。产品可识别的带货视频也可入样，并分散到不同产品、达人和推广活动。给非带货的实测、评测视频及未优先入选的视频留抽查份额，按当次预算和新增有效线索调整。对入选视频用 `tikhub.tiktok.video.comments` 传 `aweme_id` 取一页正文。验首次回包的 `data.comments` 及分页字段，正文和覆盖按[留档规则](collection.md#留档字段)保存。
- **从评论找问题。** 提取第一手使用缺点及其发生条件、后果或替代做法。把购买前对尺寸、兼容性、耐用性等的疑问留作待验证线索。核对评论所指产品与视频中的产品是否一致，无法确认时保留待核状态。首轮和补证评论都进入[跨来源的问题归纳与补证](collection.md#评论归纳与补证)，按问题记录实际用途和处理结果。
- **定向补证。** 复用已存评论首页。发现具体问题后，依据返回的 `cursor` 和 `has_more` 按证据缺口翻页，必要时展开相关回复。用产品别名、使用场景和故障表述找其他达人的视频、独立评测或其他平台的讨论，核实同一问题是否重复出现。归并同一素材与已确认的同一推广活动。
- **固定对照。** 固定公开账号的 ID 或用户名、入口、排序、地区及页深。用实际发布时间划窗，将所有符合采样口径的去重内容计入分母。

### TikTok 历史回查与日期复核

- **历史入口。** 按覆盖表逐格取指定日期段：用 `tikhub.tiktok.search.videos` 按关键词和目录支持的日期或排序参数取视频；按已识别话题用 `tikhub.tiktok.hashtag.detail` 解析 `tag_name` 后，用 `tikhub.tiktok.hashtag.videos` 翻页；按创作者用 `tikhub.x.tiktok-app-v3-fetch-user-post-videos` 取作品列表。入口未提供日期参数时，按返回的 `create_time` 本地筛入窗，并记录实际扫到的页深与时间跨度。
- **日期复核。** 以 `aweme_id` 回查 `tikhub.tiktok.video.detail` 的 `create_time`（按当期目录核对单位与时区），换算到报告时区判窗。搜索结果的 `aweme_info` 与详情不一致或缺失时以详情为准；两者都不可靠的只留作线索，不计入覆盖。
- **备用路径。** 搜索在指定日期段低产时，改用话题标签页、垂直账号作品列表、Explore 大类或视频详情相关推荐，并保留实际入口与页深；仍无可用入口时，记录已试入口和受限原因。

## Reddit

用于发现具体任务、痛点、使用体验、缺陷、替代方案及未满足需求。此类研究优先单独检索评论正文，同时保留帖子搜索。帖子搜索须结合场景社区列表、相关帖评论树或其他适用来源。只有帖子搜索可用时，先把结果记为待核线索并报告缺口。 [Reddit 搜索说明](https://support.reddithelp.com/hc/en-us/articles/19695647891988-How-does-Reddit-search-work)

### 广采社区与评论

用 Reddit 的 Communities 搜索或 `tikhub.x.reddit-app-fetch-dynamic-search` 的 `search_type=community` 找社区，还可循原帖发现相关 Subreddit。覆盖不同主题和规模，抽样近期列表，周榜作为补充。从全站或多个社区分别横搜通用的求助、替代、失败与改造表达，保留帖子检索，同时独立检索评论正文并回溯主帖。记录实际命中的社区及去重覆盖。

### 候选补查的组查询方法

样本已出现具体问题或当次任务已有研究对象时，再拆出人群、任务、障碍、现有做法及可能推翻判断的搜索词，定位相关社区。

同一个问题分别用多组简短的口语查询。已知形态可用产品别名配一个问题表达，例如 `spin scrubber` 搭配 `returned it`。形态未知时查任务或障碍，例如 `cleaning bathtub` 搭配 `bending over`。用 `I wish`、`annoying`、`too bulky` 找未满足条件，用 `keeps breaking`、`doesn't work` 找失败，用 `alternative to`、`ended up using`、`workaround`、`made my own` 找替代。短语、布尔和社区限定按各入口已核实的语法使用。

### 检索与取数

| 入口 | 用法 |
|---|---|
| 社区帖子列表 | 用 `anyapi.reddit.subreddit_posts` 取近期帖或用 `sort=top`、`timeframe=week` 筛周榜。周榜受限时用可用的 `hot` 或近期列表，也可用 `tikhub.x.reddit-app-fetch-subreddit-feed` 的 `HOT` 或 `NEW`。记录实际排序和原帖发布时间。 |
| 帖子关键词与社区定向搜索 | 用 Reddit 的 Posts 或社区内搜索，也可用 `scrapecreators.reddit.search.posts` 的 `filter=posts`。社区限定后抽查结果实际所属的 Subreddit。 |
| 独立评论关键词搜索 | 用 Reddit 搜索结果的 Comments 标签查全站或所选社区。Treg 可给 `scrapecreators.reddit.search.posts` 传 `query` 和 `filter=comments`，或给 `tikhub.x.reddit-app-fetch-dynamic-search` 传 `query` 和 `search_type=comment`。抽验结果确为评论正文，并能定位所属主帖。 |
| 指定帖内的评论树 | 按主帖链接在帖内查找，或给 `scrapecreators.x.v1-reddit-post-comments` 传 `url`。也可给 `tikhub.x.reddit-app-fetch-post-comments` 传 `post_id=t3_<id>`。TikHub 首包的 `data.postInfoById` 为空时，先核对前缀、ID 和帖子状态。按返回游标补必要分支。 |
| 外部或语义搜索 | 使用 Google `site:reddit.com` 定位原帖或评论。若有获准且能返回原文链接的语义搜索入口，可用较完整的自然语言描述任务及场景。 |

按当期目录核对接口能力、获准用途、参数和费用。先查一页并抽验结果类型、正文、原帖归属、日期及分页，再扩大。先用相关性排序定位，再按缺口试最新或其他适用排序和时间范围。上述两个接口的评论模式按评论的实际发表日期筛选。`timeframe` 和 `time_range` 分别用于各自的帖子模式。分别核对主帖和评论日期，按当期窗口记录用途。 [Reddit 搜索语法](https://support.reddithelp.com/hc/en-us/articles/19696541895316-Available-search-features) · [Reddit 排序说明](https://support.reddithelp.com/hc/en-us/articles/19695706914196-What-filters-and-sorts-are-available) · [TikHub 搜索接口](https://docs.tikhub.io/369454687e0) · [Google 搜索语法](https://support.google.com/websearch/answer/2466433)

### 调整、复查与停搜

- 帖子相关性低时，用入口支持的精确短语、布尔运算或社区限定重查，并行检索独立评论。仍不足时，可切换到获准的外部或语义搜索。逐条按实际任务、场景和语义判断相关性。
- 评论结果少时，先减少必选词或改用同义词和口语，再换相关社区或扩大许可窗口，也可展开相关帖的评论树。扩大后按实际日期和用途留档。单次无命中只反映当次查询的覆盖。
- 从已核实的命中提取用户术语、产品名、问题表达、场景、替代方案和社区，用于下一轮查询。主动找满意体验、反例和实际解决问题的现有做法，例如结合形态查 `works well` 或 `no issues`。
- 以每次请求新增的有效证据数衡量产出率，证据须经回溯、去重且与研究问题相关。按入口记录实际覆盖、请求数和有效证据数。对已知问题的定向查询，可在问题已有充分覆盖、连续几轮仅有少量新增有效证据或达到当次预算时结束。首轮广采按[全批停止条件](collection.md#何时停采)判断。保持相关性标准，报告实际停搜原因、失败或访问限制、证据缺口及未验证假设。

### 回溯与留档

- 高价值评论先沿永久链接核对所属主帖，并尽可能恢复父评论及相关回复。图片帖核实实物和操作。搜索片段、AI 摘要、形态待核的图片和缺上下文的评论留作待核线索。
- 在许可范围内留存必要原文、主帖及评论的永久链接、Subreddit、各自发布日期、Post ID、Comment ID、可得的父评论 ID 与用于去重的公开作者标识。记录场景、具体问题、失败原因或待核处、已尝试的办法、替代方案，以及证据直接支持或反驳的判断。将用户自述与研究推断分别注明。
- 以 ID 或规范链接去重并追溯交叉发布、转载及重复引用。分别核算独立作者和独立讨论串。同一作者的多条评论可以补细节，作者计数按同一人归并。
- 取数和留存前核对 Reddit 及服务商的数据访问、使用、商业许可和删除政策。只使用本次用途获准的渠道和当前可访问的公开内容，遵守访问限制。发现已删除、被移除或无权访问的内容时，将其从证据和报告中移除，并按适用政策清理留档副本。缓存与旧回包不得用于恢复该内容。 [Reddit 数据使用政策](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) · [Reddit 删除规则](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki)

### 固定对照与热度

固定对照沿用同批社区的 `sort=new`，固定入口与页深，保留原帖 ID、时间、内容形式和可比覆盖。关键词搜索和评论树按发现或补证留档。评论检索用于找亲历用户和母帖。打开相关帖子按统一排序和页深核查评论，保留评论发布时间、作者、母帖 ID 和是否仍有后页。固定对照采用事先统一的正文或评论读取规则。 [热度计数口径](hotness.md#证据核实)

### Reddit 历史回查与日期复核

- **历史入口。** 按覆盖表逐格取指定日期段：用 `anyapi.reddit.subreddit_posts` 的近期列表或经核实的排序、时间范围参数；用 `scrapecreators.reddit.search.posts` 与 `tikhub.x.reddit-app-fetch-dynamic-search` 的帖子或评论模式，按各自的 `time_range`、`timeframe` 限定日期；指定帖内用评论树入口翻页。逐格记录入口、排序、页深和实际返回量。
- **日期复核。** 主帖与评论分别按 `created_utc` 换算到报告时区判窗；帖子模式按主帖时间、评论模式按评论实际发表时间筛选，两者不可混用。搜索时间参数只用于缩小范围，入窗以逐条核对的 `created_utc` 为准。已删除、被移除或无权访问的内容按[回溯与留档](#回溯与留档)的删除规则从覆盖计数中移除。
- **备用路径。** 全站搜索低产时，改用相关 Subreddit 的 `new` 列表、社区内搜索或外部搜索 `site:reddit.com` 补该日期段；评论模式低产时，改用帖子模式或直接打开候选帖评论树。记录各入口实际覆盖的日期段。

## YouTube

首轮从多个频道抽取近期原创长视频及 Shorts，覆盖不同规模和创作主题。可按平台大类或通用实操、比较、维修和改造表达找频道与作品，优先打开新频道，并核对实际发布日期。归纳出候选后，再用长视频或 Shorts 补设计与使用证据。按同频道、同形式和相近发布后时长参考播放量。 [YouTube API 变更记录](https://developers.google.com/youtube/data/revision_history) · [Shorts 播放口径](https://support.google.com/youtube/thread/333869549?hl=en&msgid=359301754)

### 定向设计取证

先写下要回答的问题，再用 `tikhub.youtube.search.videos` 搜形态或场景搭配取证词。保留实际日期范围、视频类型和排序，按原视频日期判入窗。

| 取证任务 | 查询词举例 | 核对细节 |
|---|---|---|
| 安装与收折 | `difficult to set up`、`how to fold` | 使用空间、操作步骤、失败点和适用规格 |
| 改造与实测 | `DIY`、`modified`、`test` | 实际改了哪一步、测试条件、产品结构可否迁移 |
| 失败、退货或前代缺陷 | `broke`、`returned`、`problems` | 触发条件、故障位置和具体后果 |
| 长期回访 | `after 2 years`、`long-term review` | 实际使用周期、频率、损耗与使用限制 |
| 平价对比 | `budget vs`、`affordable alternative` | 产品规格、测试条件、所在市场和价格来源 |

用 `tikhub.x.youtube-web-v2-get-video-info` 核实作者、日期和互动，按需用 `scrapecreators.x.v1-youtube-video-transcript`，也可核对可访问的原视频、章节或画面。记录原链接、时间点或章节、规格、使用条件、可见商业关系和市场线索。联盟链接是商业关系线索，证据强度看实际使用及来源独立性。按实际入口核对地区参数。视频搜索曾无 `region` 或 `gl`，可从语言、使用场景和零售渠道核实市场，证据不足时留待确认。窗口外视频用于设计或符合口径的历史窗口，相邻形态标明可借鉴点及待验证条件。

### 从作品建立固定频道库

1. 从内容已核实的作品回溯创作者，按类目场景搜索垂直频道作为补充。抽查近期作品，核对是否持续覆盖相关使用场景、公开主体、商业属性和市场指向。
2. 在运行目录保存少量通过复核的来源，记录频道 ID、场景、入库依据、抽查日期和作品链接、来源属性、市场线索、固定入口及采样参数。待核创作者保留为候选。产品词搜到的频道和视频留在建库或补证记录。
3. 对选定的同批频道复取，用 `tikhub.youtube.channel.videos` 取长视频，用 `tikhub.x.youtube-web-v2-get-channel-shorts` 取 Shorts。各形式保持同一频道 ID、入口、排序、语言或市场筛选及页深。核实不到日期的 Shorts 留作线索。回包受限时可用公开频道或原视频补核，另记实际覆盖和固定样本的可比性。

### YouTube 历史回查与日期复核

- **历史入口。** 按覆盖表逐格取指定日期段：用 `tikhub.youtube.search.videos` 按关键词及目录支持的发布日期范围取视频；用 `tikhub.youtube.channel.videos` 取频道长视频（或按类目找垂直频道）、用 `tikhub.x.youtube-web-v2-get-channel-shorts` 取 Shorts 并翻页，按返回的发布日期筛入窗并记录实际扫到的页深。
- **日期复核。** 用 `tikhub.x.youtube-web-v2-get-video-info` 的发布日期核对 `videoId`、作者和日期，换算到报告时区判窗。Shorts、首播或改稿视频的各日期字段不一致时以详情为准，无法核实的留作线索、不计入覆盖。
- **备用路径。** 视频搜索在指定日期段低产时，改用已核实频道的作品列表、相关视频、播放列表或可访问原页补该日期段；仍无法取回时写明已试入口与受限范围。

## Facebook

首轮给多个公开群组留出采样量，优先从近期主帖抽取成员求助、使用体验、互荐和改造，也可少量抽样已核实的公开主页。归纳出候选后，再按需补查其相关社群。 [Meta 的社群发现说明](https://about.fb.com/news/2024/10/facebook-local-tab-messenger-communities-ai/) · [公开群组帖子接口](https://getanyapi.com/api/facebook/group-posts)

- **发现和采样公开群组。** 通过已有来源、样本线索或 `treg.web.search` 找不同主题、地区或语言的公开群组。可用 `scrapecreators.x.v1-facebook-group` 核实公开状态、群组 URL、主题和近期主帖。按当前说明给 `anyapi.facebook.group.posts` 传公开群组 `url`。首轮优先 `CHRONOLOGICAL`，必要时用 `RECENT_ACTIVITY` 或 `TOP_POSTS` 补查。以原帖发布时间入窗，重新活跃的旧帖作背景。
- **备用入口。** 按缺口用 `scrapecreators.x.v1-facebook-profile-posts`、`scrapecreators.x.v1-facebook-profile-reels` 补经核实的公开主页及原创 Reels，或用 `justoneapi.x.facebook-search-post-v1` 定向找公开原帖。注明实际群组或主页、样本量及未覆盖范围。
- **固定对照与取证。** 若将群组作为固定来源，用同批群组和 `sort=CHRONOLOGICAL` 复取。公开主页帖子与 Reels 分开记录。用 `scrapecreators.x.v1-facebook-post-comments` 补可验证的具体成员反馈，同一帖或视频按规范链接、原帖 ID 及已确认的转载关系归并。

### Facebook 历史回查与日期复核

- **历史入口。** 按覆盖表逐格取指定日期段：对每个公开群组 URL 用 `anyapi.facebook.group.posts` 的 `CHRONOLOGICAL` 翻页；公开主页用 `scrapecreators.x.v1-facebook-profile-posts` 和 `scrapecreators.x.v1-facebook-profile-reels`；需要定向补帖时用 `justoneapi.x.facebook-search-post-v1`。记录群组或主页、排序、页深和实际扫到的日期范围。
- **日期复核。** 按原帖发布时间判窗；`RECENT_ACTIVITY`、`TOP_POSTS` 只用于补查，重新活跃的旧帖按原发布时间作背景，不计入当期窗口。缺发布时间或只有相对时间的帖子留作线索，不计入覆盖。
- **备用路径。** 群组列表在指定日期段低产时，改用公开主页帖子或 Reels、群组内搜索、外部搜索 `site:facebook.com` 或 `treg.web.search` 找公开原帖；仍取不回时写明已试入口和受限日期段。
