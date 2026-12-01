# 分平台采样策略

在[共用采样规则](collection.md)下，按使用场景选择各平台的发现入口。先筛实物展示和可能用实体解决的使用问题，再核对值得追查的内容。将发现样本与固定对照分别记录，使用实际可核实的日期、排序和分页范围。

## TikTok

重点看**公开视频里的实物和真实使用场景**，优先看高互动的达人带货、使用演示、前后对比、临时做法和自制改造。按同类视频、相近发布后时长比较播放量，辅看分享和评论。公开话题榜的排名适用于话题，单条视频的表现按视频自身数据核对。 [TikTok 趋势说明](https://ads.tiktok.com/resources/help/article/how-to-use-trends?lang=en) · [商业内容标识](https://support.tiktok.com/en/business-and-creator/creator-and-business-accounts/promoting-a-brand-product-or-service)

- **发现。** 用 `anyapi.tiktok.trending_hashtags` 按任务市场和可用的榜单周期查宽话题，默认 `region=US`、`period=7`，先从跨行业宽话题和不同使用场景取样，按实际返回的覆盖记录。用 `tikhub.tiktok.hashtag.videos` 按数字 `challengeID` 查话题视频。只有话题名时，先用 `tikhub.tiktok.hashtag.detail` 解析 ID。话题覆盖有限时，改从垂直达人的近期公开视频筛选。仍有缺口时，用 `tikhub.tiktok.search.videos` 查宽场景或泛话题，标为降级发现。
- **固定对照。** 用 `tikhub.x.tiktok-app-v3-fetch-user-post-videos` 固定公开创作者账号，保存账号 ID 或用户名、排序、地区和页深。按实际发布时间取近期视频，合格内容都纳入固定样本。
- **取证。** 用 `tikhub.tiktok.video.detail` 按视频 ID 核对作者、发布时间和可得互动。查看公开画面或讲解，也可用 `scrapecreators.x.v1-tiktok-video-transcript` 查可用字幕。记录画面中的实物、使用难题或临时做法及对应证据。按需读 `tikhub.tiktok.video.comments`。记录可见的付费合作、同素材或同一推广线索，形态无法确认时留待观察。采样限于公开视频及评论，排除 TikTok Shop 商品、订单和销量数据。

## Reddit

重点读**垂直社区的主帖和讨论串**，优先读具体使用场景里的求助、反复遇到的麻烦、体验反馈、比较及改造做法。票数和评论数帮助挑选值得读的帖子，产品证据来自具体的使用、比较或求购内容。 [Reddit 社区与讨论](https://redditinc.com/policies/reddit-rules) · [社区帖子接口](https://getanyapi.com/api/reddit/subreddit-posts)

- **发现。** 用 `anyapi.reddit.subreddit_posts` 读相关社区的 `sort=hot`，或用 `sort=top`、`timeframe=week` 取本周靠前的帖子。按原帖发布时间核对实际窗口。周榜不可用时可用同社区的 Hot 或近期帖，说明实际排序和覆盖。列表取数受限时可用 `tikhub.x.reddit-app-fetch-subreddit-feed` 的 `HOT` 或 `NEW`。
- **固定对照。** 用同一批社区的 `sort=new`，固定页深并留存原帖日期和去重 ID。
- **取证。** 按原帖链接用 `scrapecreators.x.v1-reddit-post-comments` 补读必要评论，用 `scrapecreators.reddit.search.posts` 按候选产品词补查。评论者可提供具体证据，独立发帖者和日期覆盖按原帖核算。交叉发布追到原帖，按同源证据规则归并。

## YouTube

重点看**垂直频道的长视频教程、场景演示、改造和实测**，从章节、字幕或画面确认使用过程、实际难题和涉及的实物。官方 `mostPopular` 接口当前聚焦音乐、电影和游戏榜。消费品发现以垂直频道为主。 [YouTube API 变更记录](https://developers.google.com/youtube/data/revision_history) · [Shorts 播放口径](https://support.google.com/youtube/thread/333869549?hl=en&msgid=359301754)

- **发现。** 从相关频道近期的 `Videos` 内容挑选横评、安装、教程和场景演示。按同频道、同形式和相近发布后的时长看播放表现。频道覆盖不足时，用 `tikhub.youtube.search.videos` 按宽场景补采，例如 `type=video`、`upload_date=this_week`，以实际日期入窗。
- **固定对照。** 用 `tikhub.youtube.channel.videos` 取常规视频，用 `tikhub.x.youtube-web-v2-get-channel-shorts` 取同频道 Shorts。按平台提供的内容形式分别取样和比较。Shorts 用于发现时，在 Shorts 样本中筛选。
- **取证。** 按视频 ID 用 `tikhub.x.youtube-web-v2-get-video-info` 核对日期和互动，按需用 `scrapecreators.x.v1-youtube-video-transcript` 查可用字幕。记录能确认产品、使用难题或改造办法的章节或视频时间点。发布时间仍无法核实的 Shorts 留作线索。

## Facebook

重点读**公开兴趣群组里的真实使用场景和成员互助**，从日常生活、爱好等讨论中找求助、具体麻烦、临时做法和实物互荐。群组帖子优先读主帖和能解释场景或实物用法的回复。公开主页及 Reels 可补原作者的展示，Reels 的时长按内容实际记录。 [Meta 的社群发现说明](https://about.fb.com/news/2024/10/facebook-local-tab-messenger-communities-ai/) · [公开群组帖子接口](https://getanyapi.com/api/facebook/group-posts)

- **发现。** 用已有来源或 `treg.web.search` 找相关公开群组，用 `scrapecreators.x.v1-facebook-group` 核对群组 URL、名称和公开状态。用 `anyapi.facebook.group.posts` 的 `sort=TOP_POSTS` 找讨论，必要时补查 `RECENT_ACTIVITY`。入窗以原帖发布时间为准，重新活跃的旧帖可作背景。群组覆盖不足时，用 `scrapecreators.x.v1-facebook-profile-posts` 和 `scrapecreators.x.v1-facebook-profile-reels` 补采经核实的公开主页及原创 Reels。
- **固定对照。** 对相同群组用 `sort=CHRONOLOGICAL` 取样。公开主页帖子和 Reels 分别留存入口、真实账号及分页覆盖。
- **取证。** 用 `scrapecreators.x.v1-facebook-post-comments` 补读具体成员回复。按规范化原帖链接、帖子 ID 或视频 ID 归并主页帖子和 Reels 中的同一内容。有必要时用 `justoneapi.x.facebook-search-post-v1` 定向补查候选产品，记录实际日期和查证范围。
