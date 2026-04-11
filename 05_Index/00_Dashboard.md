# MindForge 操作手册

> 最后更新：2026-04-10

---

## 一、先记住这几个入口

- `Telegram`
  你的日常记录入口，适合体重、饮食、运动、生理期、闪念。
- `飞书群`
  你的内容收藏入口，适合转发链接或纯文本资料。
- `微信读书`
  你的阅读摘录入口，适合同步高亮和笔记。
- `03_Main/`
  你的长期知识层，适合把收集过的内容继续整理成 Knowledge、Questions、Essays 和周回顾。

---

## 二、日常怎么用

### 早晨

1. 在 Telegram 频道发记录，例如：
   > 今天早上 134.5 斤
2. 运行：
   ```bash
   ./scripts/run.sh telegram
   ```
3. 打开今天的 `01_Daily/YYYY-MM/YYYY-MM-DD.md` 看编译结果。

说明：

- 这条命令现在不是直接改 Daily，而是先把 Telegram 消息写进 raw archive，再编译到 `01_Daily/`、`02_Journal/` 和三个 tracker。

### 什么时候才手动新建每日记录

默认不建议直接手动新建 `01_Daily/`。

因为它现在本质上是 Telegram compile 生成的视图，不是完全自由编辑页。

优先顺序建议是：

1. 只是今天还没同步：先跑 `./scripts/run.sh telegram`
2. 需要补历史消息：先用 `./scripts/run.sh telegram-import /path/to/result.json`，再跑 `./scripts/run.sh telegram-compile`
3. 只有在“这一天没有可导入的 Telegram 原始记录，但你又确实想先手写一页”时，才手动新建

如果你确实要手动新建：

- 用 `04_Templates/daily_note.md` 起一页骨架
- 把它当临时补录，不要假设 tracker 会自动同步
- 如果之后同一天重新跑 Telegram compile，这页内容可能被重排，健康类字段也不会自动回写 tracker
- 手动改了体重、运动、生理期后，可以直接叫我帮你同步对应 tracker

### 白天

Telegram 可以随手发，格式不用太拘谨：

| 发什么 | 系统通常会怎么处理 |
| --- | --- |
| `中午吃了一碗拉面` | 归到饮食记录 |
| `去健身房跑步 30 分钟` | 归到运动记录，并更新运动 tracker |
| `今天月经来了第一天` | 归到生理期记录，并更新周期 tracker |
| `晚上 136.2 斤` | 归到体重记录，并更新体重 tracker |
| 其他想法 | 归到闪念 |

飞书群里转发链接：

- 小红书 / YouTube / 抖音 / X / 微信公众号 / 其他 URL 都可以
- 运行 `./scripts/run.sh feishu` 后会归档到 `00_Source Materials/`

### 同步飞书后，应该看到什么

一次正常的飞书同步，通常会带来三类结果：

- 对应内容写进 `00_Source Materials/{平台}/`
- 当天 `02_Journal/YYYY-MM/YYYY-MM-DD.md` 的 `## 📥 今日收集` 多一条链接
- 相关 tag 索引更新到 `06_Tags/`

补充说明：

- 同一条飞书消息重复跑，一般不会再生成第二份 note
- 幂等主要依赖 source note 里的 `source_id: feishu:{message_id}`

### 飞书 note 里的 `capture_status` 怎么看

同步后如果你打开某篇 source note，常见会看到这三个状态：

- `full`
  说明正文或证据相对完整，后续可以直接整理
- `partial`
  说明只保住了部分正文、分享文案或部分证据，但已经可用
- `metadata_only`
  说明目前主要只有标题、链接或少量元信息

怎么用这个字段：

- `full`：可以直接进入整理或写作
- `partial`：如果内容重要，建议用 Web Clipper、截图、高亮再补一轮
- `metadata_only`：先别急着整理，优先补正文证据

微信读书同步：

1. 先登录 [微信读书网页版](https://weread.qq.com/)
2. 运行：
   ```bash
   ./scripts/run.sh weread
   ```

当前真实逻辑：

- 脚本优先自动读取浏览器里的 `weread.qq.com` cookie
- 默认优先扫描“上次同步后打开过、且有标注的书”
- 只有首次运行或手动 `--full-rescan` 时，才按最近书单回扫
- 回扫默认上限 `3` 本，可用 `--limit` 调整
- 结果会进入 `00_Source Materials/微信读书/`，并更新当天 `02_Journal/...` 的 `## 📥 今日收集`
- 不会写入 `01_Daily/`

### 晚上

1. 如果你想把飞书和 Telegram 一起拉一遍，运行：
   ```bash
   ./scripts/run.sh
   ```
2. 打开今天的 `02_Journal/YYYY-MM/YYYY-MM-DD.md`
3. 在 `## 📝 今日思考` 里写当天复盘
4. 也可以直接对我说“今天怎么样”，让我帮你总结

注意：

- `./scripts/run.sh` 默认只同步飞书和 Telegram，不包含微信读书

### Journal 怎么写，哪些地方尽量别动

`02_Journal/YYYY-MM/YYYY-MM-DD.md` 现在更像“当天聚合页”，三块分工最好分开用：

- `## 📥 今日收集`
  主要给飞书和微信读书自动追加条目
- `## 💡 今日闪念`
  主要给 Telegram Daily 链接做导航
- `## 📝 今日思考`
  这是最适合你自由手写的区域

推荐做法：

- 想写当天复盘、感受、结论，优先写在 `## 📝 今日思考`
- 想对某条收集内容发表评论，也优先在 `## 📝 今日思考` 里引用它，而不是把 `## 📥 今日收集` 改成手写区
- 如果你想长期保留一段稳定判断，最好继续整理到 `03_Main/`

注意：

- 尽量保留这三个 section 标题原样不动
- `## 📥 今日收集` 和 `## 💡 今日闪念` 仍然可能被脚本继续补链接或追加条目
- `Journal` 适合当天聚合，不适合拿来长期堆很长的主题笔记

---

## 三、每周怎么用

每周想做一次回顾时，直接说：

> 帮我做周回顾

我会按当前库里的内容去汇总：

- 本周 `01_Daily/`
- 本周 `02_Journal/`
- 本周新增的 `00_Source Materials/`
- 本周已经冒出来但还没整理完的问题

并写到 `03_Main/周回顾/YYYY-WW.md`。

### 做周回顾前，最好先同步

周回顾只会总结“已经进库”的内容，不会替你额外去外部平台现抓。

所以如果你想让这周回顾尽量完整，推荐先做：

1. `./scripts/run.sh`
2. 如果这周也有新的微信读书摘录，再跑 `./scripts/run.sh weread`

### 周回顾默认按什么范围

默认可以理解成“当前本地这一周”的回顾。

如果你想指定范围，最好直接说清楚，例如：

- `帮我做 2026-W15 周回顾`
- `帮我做 4 月 1 日到 4 月 7 日的周回顾`

如果同一周已经有一页周回顾，我通常会优先更新那一页，而不是再新建第二份。

---

## 四、资源采集怎么理解

### 自动采集优先

适合：

- `Web`
- `微信公众号`
- `YouTube`
- `X`
- `微信读书`

当前自动链路：

- 飞书脚本会尽量抓标题、正文、摘要、标签
- 微信读书脚本会抓划线和笔记
- Tag 文件会自动更新

### 闭环平台接受“证据包”

适合：

- `小红书`
- `抖音`

当前原则不是执着于全文自动抓取，而是保留足够证据：

- 链接
- 标题或简介
- 可见文本
- 关键截图
- 一句话为什么保存

如果自动抓不全，优先用 Web Clipper、高亮、截图来补强。

### Web Clipper 怎么用

它现在更适合做两类事：

- 自动抓不全，但这条内容你确实想留
- 平台比较闭环，先保住证据，再慢慢整理

推荐流程：

1. 先在原页面做剪藏或高亮，至少保住这些信息：
   - 原始链接
   - 标题或简介
   - 你能看到的关键正文
   - 关键截图
   - 一句“为什么要存”
2. 在对应平台目录新建一个 source note：
   - 普通网页放 `00_Source Materials/Web/`
   - 微信公众号放 `00_Source Materials/微信公众号/`
   - 小红书放 `00_Source Materials/小红书/`
   - 抖音放 `00_Source Materials/抖音/`
3. 用 `04_Templates/source_note.md` 作为骨架，至少补全：
   - `source`
   - `title`
   - `date`
   - `time`
   - `url`
   - `tags`
4. 正文里优先写三样：
   - 一小段摘要
   - 剪藏下来的关键内容或截图
   - 你自己的一句判断、疑问或保存理由
5. 如果只是先留证据，也没关系：
   - 内容不必一次整理完
   - 但不要只留一个裸链接

一个最小可用标准是：

- 以后回看时，能知道这是什么
- 能看出它为什么重要
- 至少保留了一部分可验证内容

剪完之后的后续动作：

- 想补标签或重建 tag 索引：运行 `./scripts/run.sh retag`
- 想把这条内容整理进长期知识：直接对我说 `整理这个主题` 或 `把这篇整理成 Knowledge`

注意：

- Web Clipper 目前是“手动补强流程”，不是单独的自动导入链路
- 没有 frontmatter 的笔记不要当 source note 保存
- 特别重要但自动抓不全的内容，优先保留截图和一句保存理由

### 手动补 note 时，tag 怎么写

手动建 source note 时，tag 先遵守这几个简单规则：

- 写主题，不写平台词
- 用短语，不用单字，不用标点
- 分类沿用固定目录：
  `AI与编程`、`产品与设计`、`方法与学习`、`文学与诗歌`、`历史与人文`、`社会与性别`、`情感与关系`、`哲学与思考`、`健康与生活`、`待整理`
- 拿不准时，先保守写 `待整理`

一个直观判断方法是：

- 好 tag 应该能帮你以后按主题回找材料
- 不好的 tag 往往只是平台名、情绪词、单个字，或者太泛的空词

### `retag` 会做什么

`./scripts/run.sh retag` 不是只修当前一篇，而是一次全库重算。

它会：

1. 为全部 source notes 重新生成 tags
2. 覆写 frontmatter 里的 `tags`
3. 清空并重建整个 `06_Tags/`

所以更适合这些场景：

- 你刚手动补了很多 note，想统一整理标签
- 你觉得当前标签整体风格需要重算
- `06_Tags/` 已经明显和 source notes 不一致

如果你只是想微调某一篇的标签，也可以直接叫我改那一篇，不一定要整库跑 `retag`。

---

## 五、知识沉淀怎么落到 03_Main

`03_Main/` 现在已经明确分成四类：

```text
03_Main/
├── Knowledge/
├── Essays/
├── Questions/
└── 周回顾/
```

建议这样用：

- 还在形成判断：先写到 `Questions/`
- 已经有稳定理解：更新 `Knowledge/`
- 准备成稿表达：写到 `Essays/`

### 整理主题 / 写文章时，我通常会怎么做

当你说：

- `整理 AI代理`
- `整理最近关于体重和周期的记录`
- `写文章：AI时代的学习方式`

我通常会按这个顺序工作：

1. 先检索相关材料
   - `06_Tags/`
   - `00_Source Materials/`
   - `01_Daily/`
   - `02_Journal/`
2. 优先看有没有已存在的 `03_Main/` 页面可更新
3. 再决定最合适的落点：
   - 稳定判断 -> `Knowledge/`
   - 继续追问 -> `Questions/`
   - 对外表达或成稿草稿 -> `Essays/`
4. 最后把材料编成一页更稳定的内容，而不是只做零散摘抄

默认情况下：

- 你只给主题，不给时间范围，我会尽量检索库里所有相关材料
- 你如果给了范围、标签或某几篇来源，我会优先按你指定的范围整理

### 整理完成后，通常会更新什么

如果这次整理对长期知识层有实质变化，通常还会顺手更新这些索引：

- `05_Index/index.md`
  让新页或重要页能被导航到
- `05_Index/log.md`
  记录知识层的重要新增或明显变化
- `05_Index/open_questions.md`
  当新问题出现，或已有问题状态变化时更新

简单理解就是：

- `03_Main/` 放内容本体
- `05_Index/` 放导航和变化记录

你可以直接这样叫我做事：

- `整理 AI代理 的笔记`
- `帮我把最近关于体重和周期的记录整理一下`
- `写文章：AI时代的学习方式`

---

## 六、命令速查

```bash
./scripts/run.sh
./scripts/run.sh feishu
./scripts/run.sh telegram
./scripts/run.sh telegram-ingest
./scripts/run.sh telegram-compile
./scripts/run.sh telegram-compile --all
./scripts/run.sh telegram-compile --from-date 2026-04-01 --to-date 2026-04-08
./scripts/run.sh telegram-import /path/to/result.json
./scripts/run.sh weread
./scripts/run.sh weread --full-rescan
./scripts/run.sh weread --limit 5
./scripts/run.sh retag
./scripts/run.sh test
```

补充说明：

- `telegram`
  先 ingest raw，再 compile
- `telegram-ingest`
  只拉 raw，不改 Daily
- `telegram-compile`
  只从 raw 重编译视图
- `telegram-import`
  用 Telegram Desktop 导出的 `result.json` 补录历史消息
- `weread --full-rescan`
  忽略当前微信读书增量状态，按最近书单重新回扫
- `retag`
  重新为全部 source notes 生成 tags，并重建整个 `06_Tags/`
- `test`
  用本地 `scripts/test_data.json` 跑 Telegram 测试模式

### 重编译命令会改什么

这几条命令都不只是“看一下”，而是真的会重算视图：

- `./scripts/run.sh telegram-compile`
  会按指定或待编译日期重建对应的 `01_Daily/`
- `./scripts/run.sh telegram-compile --all`
  会对全部 Telegram raw 记录做一次全量重编译
- `./scripts/run.sh telegram-compile --from-date ... --to-date ...`
  会只重编译指定日期范围

重编译通常会影响：

- 对应日期的 `01_Daily/`
- 对应日期 `02_Journal/...` 里与 Telegram 相关的链接补充，主要是 `## 💡 今日闪念`
- 三个 tracker：
  `weight_tracker.md`、`exercise_tracker.md`、`period_tracker.md`

所以更适合这些场景：

- 你刚导入了 Telegram Desktop export
- 你想按日期范围补编历史记录
- 你明确想让 Daily / tracker 重新按 raw 结果计算一遍

注意：

- 重编译不会把你手动写在 `01_Daily/` 里的内容当作事实源
- 如果某些健康字段是你手动改的，最好直接叫我同步 tracker，不要指望 compile 自动理解你的手工改动

---

## 七、常见问题

**Q：运行报 `KeyError`**

A：通常是根目录 `.env` 缺失或配置不完整，先检查 `.env`。

**Q：飞书消息抓不到**

A：先检查 `scripts/.feishu_last_time`。如果要强制从更早时间补拉，可以删掉它再重跑。

**Q：Telegram 没同步到 Daily**

A：现在 Telegram 是两段式：

1. raw 在 `scripts/data/telegram/raw/`
2. 待编译日期和 offset 在 `scripts/data/telegram/state.json`

如果要补历史，优先：

1. `./scripts/run.sh telegram-import /path/to/result.json`
2. `./scripts/run.sh telegram-compile`

**Q：微信读书同步失败**

A：按这个顺序排查：

1. 先确认你已登录网页版
2. 再跑 `./scripts/run.sh weread`
3. 如果自动读取 cookie 失败，再手动从浏览器 DevTools 复制 `wr_skey`
4. 如果你登录的是 Safari 但仍失败，优先改在 Chrome 登录后重试

**Q：我手动改了 Daily，为什么 tracker 没跟着变**

A：因为 tracker 不是监听文件改动的，而是由 Telegram compile 生成的。你只要告诉我改了哪天、改了什么，我可以直接帮你同步对应 tracker。

---

## 八、文件夹分工

| 文件夹 | 存什么 | 主要谁来写 |
| --- | --- | --- |
| `00_Source Materials/` | 归档后的来源内容 | 飞书脚本、微信读书脚本、你手动补强 |
| `01_Daily/` | Telegram 编译出的每日记录 | Telegram compile |
| `02_Journal/` | 当日汇总和 tracker | Telegram / 飞书 / 微信读书共同维护 |
| `03_Main/` | 长期知识层 | 你手写 + 我辅助整理 |
| `04_Templates/` | 模板 | 不写实际内容 |
| `05_Index/` | 操作手册、系统说明、索引 | 你和我共同维护 |
| `06_Tags/` | tag 索引 | 脚本自动重建或追加 |

---

## 九、最常用的提问方式

- `看一下今天的 01_Daily，帮我总结`
- `把最近 AI代理 相关笔记整理成一页 Knowledge`
- `我手动改了 4 月 2 日的体重，顺手帮我同步 tracker`
- `帮我做周回顾`
- `同步飞书`
