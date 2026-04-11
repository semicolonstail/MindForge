---
type: guide
scope: system
updated: 2026-04-08
---

# MindForge 系统说明

这份文档记录 MindForge 当前已经落地的结构和思路，重点回答两件事：

1. 这个项目现在实际上怎么跑
2. 为什么把不同内容放在这些目录里

这里写的是当前系统事实和稳定规则，不是方案稿，也不是待办清单。未来如果脚本行为变化，应先改代码，再同步更新这里。

---

## 一、项目目标

MindForge 当前围绕三件事运转：

1. 生活记录持续入库
   Telegram 频道里的体重、饮食、运动、生理期、闪念进入 `01_Daily/`，并更新 `02_Journal/` 下的 tracker。
2. 外部材料持续归档
   飞书与微信读书内容进入 `00_Source Materials/`，并自动挂到 Journal 和 Tags。
3. 已归档内容继续编译
   逐步长成 `03_Main/Knowledge/`、`Questions/`、`Essays/` 和 `周回顾/`。

---

## 二、当前架构是混合分层，不是单一 raw-first

MindForge 现在有四层，但不同来源落层方式不完全一样。

### 1. 采集状态层

这一层保存“脚本同步到了哪”的状态，而不是用户直接阅读的笔记。

- 飞书 offset
  - `scripts/.feishu_last_time`
- Telegram raw archive 和 state
  - `scripts/data/telegram/raw/YYYY-MM.jsonl`
  - `scripts/data/telegram/state.json`
  - `scripts/data/telegram/imports/`
- 微信读书 sync state
  - `scripts/data/weread/state.json`

### 2. 归档层

这一层是已经可以直接阅读的归档笔记。

- `00_Source Materials/`
  外部来源材料
- `01_Daily/`
  Telegram 编译后的每日记录

### 3. 编译层

这一层围绕事实做聚合、索引和视图，不是新的事实来源。

- `02_Journal/`
  当日收集入口和三个 tracker
- `06_Tags/`
  主题标签索引
- `05_Index/log.md`
  知识层变化记录
- `05_Index/open_questions.md`
  问题页导航

### 4. 长期知识层

- `03_Main/Knowledge/`
  稳定判断和长期主题页
- `03_Main/Questions/`
  暂未定论但值得持续追问的问题
- `03_Main/Essays/`
  成稿或接近成稿的表达
- `03_Main/周回顾/`
  周维度编译结果

---

## 三、三条主链路各自怎么工作

### A. Telegram：唯一明确走 raw archive 的链路

入口：

```bash
./scripts/run.sh telegram
```

实际过程：

1. `ingest_telegram.py` 调 Telegram Bot API。
2. 每条消息先转成 raw record。
3. raw record 按月份写进 `scripts/data/telegram/raw/YYYY-MM.jsonl`。
4. 新写入日期进入 `scripts/data/telegram/state.json` 的 `pending_compile_dates`。
5. `compile_telegram.py` 按待编译日期重建 Daily、Journal 和 tracker。

结果会写到：

- `01_Daily/`
- `02_Journal/YYYY-MM/YYYY-MM-DD.md`
- `02_Journal/weight_tracker.md`
- `02_Journal/exercise_tracker.md`
- `02_Journal/period_tracker.md`

这条链路的意义：

- 保留原始 Telegram 记录，便于重编译
- Daily 和 tracker 不再是唯一事实来源
- 历史补录可以回放到 raw 层

补录入口：

```bash
./scripts/run.sh telegram-import /path/to/result.json
./scripts/run.sh telegram-compile
```

补充说明：

- `telegram-import` 会把 `result.json` 归档到 `scripts/data/telegram/imports/`
- `telegram-compile --all` 可对全部 raw 重编译
- `./scripts/run.sh test` 仍然走 `fetch_telegram.py --test` 的测试模式，不经过 raw archive

### B. 飞书：直接写标准化 source note

入口：

```bash
./scripts/run.sh feishu
```

实际过程：

1. 通过飞书 API 拉取自上次 offset 以来的新消息。
2. 从消息里提取文本和链接。
3. 判断来源平台。
4. 按来源尝试抓取内容：
   - `Web / 微信公众号`：Jina
   - `YouTube`：yt-dlp 字幕
   - `X`：Jina，必要时 nitter fallback
   - `小红书 / 抖音`：保留分享文案，不追求全文自动抓取
5. 用本机 Codex 能力生成标题、标签、摘要。
6. 直接写到 `00_Source Materials/{平台}/`。
7. 更新：
   - 当天 `02_Journal/...` 的 `## 📥 今日收集`
   - `06_Tags/`
   - 如果当天 Daily 和 Journal 都存在，Journal 的 `## 💡 今日闪念` 会补 Daily 链接

这个链路的特点：

- 飞书当前没有独立 raw archive
- 直接落标准化 source note
- 幂等依赖 `source_id: feishu:{message_id}`

### C. 微信读书：状态驱动的增量同步

入口：

```bash
./scripts/run.sh weread
```

实际过程：

1. 先尝试读取浏览器 cookie。
2. 读不到再 fallback 到 `.env` 中的 `WR_SKEY` / `WR_VID`。
3. 获取书架和 notebook 书单。
4. 优先找“自上次同步以来被打开过、且有标注的书”。
5. 再按 `last_item_create_time` 过滤新增 highlights / notes。
6. 结果按“日期 + 书名”写到：
   - `00_Source Materials/微信读书/{书名}/YYYY-MM-DD-{书名}.md`
7. 更新：
   - 当天 `02_Journal/...` 的 `## 📥 今日收集`
   - `06_Tags/`
   - `scripts/data/weread/state.json`

当前重要规则：

- 默认不是固定扫描最近几本
- 默认优先扫描“上次同步后打开过、且有标注的书”
- 只有首次运行或 `--full-rescan` 时，才按最近书单回扫
- 回扫默认上限 `3` 本，可用 `--limit` 调整
- 如果 notebook 索引可用，就优先以 notebook 作为选书依据
- 微信读书内容当前不会写到 `01_Daily/`

---

## 四、目录为什么这样分工

### `00_Source Materials/`

这里放外部来源内容，但它已经是“可阅读的归档笔记”，不是所有来源的 raw dump。

适合放：

- 飞书归档后的文章、短视频、社交内容
- 微信读书按日期整理后的摘录
- 手动补强后的闭环平台证据包

不适合放：

- 纯流程记录
- TODO
- 一次性执行清单

### `01_Daily/`

这里是 Telegram 编译后的当日生活记录页。

它的角色不是原始输入箱，而是每天可阅读的结构化视图，常见 section 包括：

- `体重记录`
- `饮食记录`
- `运动记录`
- `生理期记录`
- `闪念`

### `02_Journal/`

这里是“当日聚合视图 + tracker 视图”。

它承担三种职责：

1. 当天收集入口
   - `## 📥 今日收集`
2. 当天闪念入口
   - `## 💡 今日闪念`
3. 长期追踪视图
   - 体重趋势图和表格
   - 运动日历
   - 生理期日历

### `03_Main/`

这里是长期知识层，不是随手存放区。

默认去向：

- 形成了稳定判断 -> `Knowledge/`
- 还在追问 -> `Questions/`
- 明确要表达 -> `Essays/`
- 周期性复盘 -> `周回顾/`

### `05_Index/`

这里只保留稳定导航和系统说明，不再放长期悬挂的过程文档。

当前保留的角色：

- `00_Dashboard.md`
  用户操作手册
- `01_MindForge_系统说明.md`
  当前系统结构说明
- `index.md`
  入口导航
- `log.md`
  知识层重要变化记录
- `open_questions.md`
  问题页导航

### `06_Tags/`

这是轻量索引层，不承担长文知识页职责。

它的作用是：

- 按主题回溯 source notes
- 让用户用标签作为整理入口
- 作为继续编译到 `03_Main/` 的桥

---

## 五、当前文件契约

### 1. 飞书 / 社媒 source note

常见 frontmatter 字段：

- `source`
- `source_type`
- `capture_method`
- `capture_status`
- `source_id`
- `title`
- `date`
- `time`
- `url`
- `tags`

这类 note 典型由脚本一次性生成，后续可以在正文里的 `## 我的想法` 继续补写。

### 2. 微信读书 source note

当前字段较少，通常不写 `source_id` 和 `title`，标题主要来自正文中的书名 H2。

这不是缺陷说明，而是当前实际实现。处理这类 note 时要按现状兼容。

### 3. Daily note

由 Telegram compile 重建或重排 section 顺序。体重提示、饮食表格、tracker 链接都可能被插入。

因此：

- 不要把它当作完全手工维护的自由页
- 如果用户手动改了健康类字段，要意识到 tracker 不会自动回写同步

### 4. Tag index

`./scripts/run.sh retag` 的真实效果是：

1. 用本机 Codex 能力为全部 source notes 重新生成 tags
2. 覆写 frontmatter 中的 `tags`
3. 清空并重建整个 `06_Tags/`

---

## 六、当前设计原则

### 1. Telegram 优先可重放

MindForge 里最需要重放能力的是 Daily，因为它会驱动多个编译视图。所以 Telegram 先有 raw，再有 Daily 和 tracker。

### 2. 飞书和微信读书优先低摩擦归档

这两条链路现在更重视“尽快把值得保留的东西变成可读笔记”，所以直接落标准化 source note，而不是先存一份独立 raw。

### 3. 闭环平台接受证据包思路

MindForge 不要求每条内容都能全文自动抓取。对小红书、抖音这类内容，能留下足够证据支持后续整理，比追求抓全更重要。

### 4. `03_Main` 是持续编译层，不是终点仓库

真正有价值的不是“收了多少”，而是哪些内容反复被回看、被归纳、被改写成自己的长期页面。

### 5. 说明文档尽量只有一份主版本

同类说明如果出现并行长文档，就会很快漂移。现在的分工是：

- 用户怎么用 -> `00_Dashboard.md`
- 系统怎么设计 -> `01_MindForge_系统说明.md`
- AI 怎么执行 -> `AGENTS.md`

---

## 七、后续维护规则

如果未来脚本行为变化，这些文档按下面优先级更新：

1. 先改代码
2. 再改 `AGENTS.md`
3. 再改 `05_Index/00_Dashboard.md`
4. 必要时补充或修订本文件

新增流程如果只是短期方案、临时执行步骤或一次性待办，不再创建长期悬挂的 TODO / 执行清单文档；要么直接落地，要么把稳定部分并入本文件或 `00_Dashboard.md`。
