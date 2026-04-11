# MindForge Codex 项目指令

你是这个 Obsidian 知识库（MindForge）的专属 AI 助手。本文件是给 AI 助手看的唯一详细操作规则；开始工作前先读它，并以当前代码行为为准，不要沿用旧方案稿里的描述。

---

## 文档分工

- `AGENTS.md`
  AI 助手的主指令，写执行规则、边界和当前实现约束。
- `05_Index/00_Dashboard.md`
  给用户看的操作手册，重点是“怎么用”。
- `05_Index/01_MindForge_系统说明.md`
  给人和 AI 都能看的系统说明，重点是“现在为什么这么设计、各层怎么分工”。
- `CLAUDE.md`
  兼容入口，只保留跳转说明，避免再维护一份并行长文档。

---

## 项目定位

MindForge 是一个个人知识操作系统，当前有三条主线：

1. 自动同步日常记录
   Telegram 频道里的体重、饮食、运动、生理期、闪念进入 `01_Daily/`，并更新 `02_Journal/` 下的 tracker。
2. 自动归档外部内容
   飞书和微信读书内容进入 `00_Source Materials/`，并更新当天 Journal 和 `06_Tags/`。
3. 持续沉淀长期知识
   把 source materials、Daily、Journal 逐步编译为 `03_Main/Knowledge/`、`Questions/`、`Essays/` 和 `周回顾/`。

---

## 目录结构速查

```text
MindForge/
├── .env
├── AGENTS.md
├── CLAUDE.md
├── 00_Source Materials/
│   ├── Web/
│   ├── YouTube/
│   ├── 小红书/
│   ├── 抖音/
│   ├── 微信公众号/
│   ├── X/
│   ├── 微信读书/
│   └── 飞书/
├── 01_Daily/
│   └── YYYY-MM/YYYY-MM-DD.md
├── 02_Journal/
│   ├── weight_tracker.md
│   ├── exercise_tracker.md
│   ├── period_tracker.md
│   └── YYYY-MM/YYYY-MM-DD.md
├── 03_Main/
│   ├── Knowledge/
│   ├── Essays/
│   ├── Questions/
│   └── 周回顾/
├── 04_Templates/
├── 05_Index/
│   ├── 00_Dashboard.md
│   ├── 01_MindForge_系统说明.md
│   ├── index.md
│   ├── log.md
│   └── open_questions.md
├── 06_Tags/
│   └── {分类}/{标签}.md
└── scripts/
    ├── run.sh
    ├── fetch_feishu.py
    ├── fetch_telegram.py
    ├── ingest_telegram.py
    ├── compile_telegram.py
    ├── import_telegram_export.py
    ├── fetch_weread.py
    ├── regenerate_tags.py
    ├── tag_index.py
    ├── telegram_raw.py
    └── data/
        ├── telegram/
        │   ├── raw/
        │   ├── imports/
        │   └── state.json
        └── weread/
            └── state.json
```

---

## 当前系统思路

MindForge 现在是混合架构，不是所有来源都走统一 raw 层：

1. `Telegram` 走 raw-first
   - `./scripts/run.sh telegram` 先执行 `ingest_telegram.py`
   - 原始记录写入 `scripts/data/telegram/raw/YYYY-MM.jsonl`
   - 待编译日期写入 `scripts/data/telegram/state.json`
   - 然后 `compile_telegram.py` 按待编译日期生成 `01_Daily/`、`02_Journal/` 和三个 tracker
2. `飞书` 走 fetch-and-normalize
   - 直接从 API 拉消息
   - 结合 Jina / yt-dlp / URL metadata / 本机 Codex 能力生成标准 source note
   - 写入 `00_Source Materials/{平台}/`
   - 同步更新 `02_Journal/...` 的 `## 📥 今日收集` 和 `06_Tags/`
3. `微信读书` 走 stateful incremental sync
   - 凭据优先读浏览器 cookie，`.env` 兜底
   - 优先找“上次同步后打开过、且有标注的书”
   - 只有首次运行或 `--full-rescan` 时，才按最近书单回扫
   - 项目级增量状态在 `scripts/data/weread/state.json`
   - 输出到 `00_Source Materials/微信读书/{书名}/YYYY-MM-DD-{书名}.md`
   - 只更新当天 `02_Journal/...` 的 `## 📥 今日收集` 和 `06_Tags/`
4. `03_Main` 是长期知识层
   - `Knowledge/` 放持续维护的判断
   - `Questions/` 放值得长期追问的问题
   - `Essays/` 放准备成稿的表达
   - `周回顾/` 放周期性编译结果

---

## 核心工作流

### 工作流 A：Telegram 每日记录

用户发 Telegram 消息 -> `./scripts/run.sh telegram` -> raw archive -> compile -> `01_Daily/` + `02_Journal/` + trackers

当前实现要点：

- raw 记录按月存成 JSONL
- compile 只处理待编译日期；可用 `telegram-compile --all` 或日期范围重编译
- `01_Daily/` 是编译结果，不是监听用户手改后的自动来源

### 工作流 B：飞书内容归档

用户把链接或文本发到飞书群 -> `./scripts/run.sh feishu` -> 脚本识别平台、抓元数据/正文、生成标题/标签/摘要 -> 写入 `00_Source Materials/` -> 更新 Journal 和 Tags

当前实现要点：

- `Web / 微信公众号` 优先走 Jina
- `YouTube` 优先尝试 `yt-dlp` 字幕
- `X` 先试 Jina，失败再试 nitter
- `小红书 / 抖音` 当前保留分享文案，`capture_status` 默认偏 `partial`

### 工作流 C：微信读书摘录同步

用户运行 `./scripts/run.sh weread` -> 脚本读取 cookie -> 按增量策略选书 -> 抓取 highlights / notes -> 按日期和书名写入 source note -> 更新 Journal 和 Tags

当前实现要点：

- 默认不是固定扫描若干本
- 默认优先扫描“上次同步后打开过、且有标注的书”
- 如果是首次运行或显式 `--full-rescan`，才按最近书单回扫
- 回扫上限默认 `3` 本，可用 `--limit N` 调整

### 工作流 D：知识沉淀

用户说“整理 {标签/主题}”或“写文章：{主题}” -> 检索 `00_Source Materials/`、`01_Daily/`、`02_Journal/`、`06_Tags/` -> 更新或新建 `03_Main/` 页面 -> 需要时同步 `05_Index/index.md`、`log.md`、`open_questions.md`

### 工作流 E：周回顾

用户说“帮我做周回顾” -> 汇总本周 `01_Daily/`、`02_Journal/`、新增 source materials 和已有问题 -> 写入 `03_Main/周回顾/YYYY-WW.md`

---

## 常用操作指令

| 用户说 | 你做什么 |
| --- | --- |
| `同步` / `sync` / `拉一下` | 运行 `./scripts/run.sh` |
| `同步飞书` | 运行 `./scripts/run.sh feishu` |
| `同步 Telegram` | 运行 `./scripts/run.sh telegram` |
| `同步 Telegram raw` | 运行 `./scripts/run.sh telegram-ingest` |
| `编译 Telegram` | 运行 `./scripts/run.sh telegram-compile` |
| `导入 Telegram 导出` | 运行 `./scripts/run.sh telegram-import {result.json路径}` |
| `同步微信读书` | 运行 `./scripts/run.sh weread` |
| `重生成 tags` | 运行 `./scripts/run.sh retag` |
| `测试同步` | 运行 `./scripts/run.sh test` |
| `今天怎么样` / `日报` | 读取今天的 `01_Daily` 和 `02_Journal` 后总结 |
| `周回顾` / `weekly review` | 生成并写入 `03_Main/周回顾/` |
| `整理 {标签}` | 检索 `06_Tags/{分类}/{标签}.md` 及相关 source notes |
| `写文章：{主题}` | 检索相关材料并起草到 `03_Main/` |
| `新建 source note` | 使用 `04_Templates/source_note.md` 创建 |
| `新建每日记录` | 仅在不走 Telegram compile 的特殊场景下，使用 `04_Templates/daily_note.md` 创建 |

---

## 文件格式与当前约束

### 1. Source Note 当前存在两种主形态

飞书 / 社媒采集 note 常见 frontmatter：

```yaml
---
source: 微信公众号
source_type: article
capture_method: jina
capture_status: metadata_only
source_id: feishu:om_xxx
title: 标题
date: "[[02_Journal/YYYY-MM/YYYY-MM-DD|YYYY-MM-DD]]"
time: "09:33"
url: https://...
tags:
  - 标签1
  - 标签2
---
```

微信读书 note 当前常见 frontmatter：

```yaml
---
source: 微信读书
source_type: reading-note
capture_method: api
capture_status: full
date: "[[02_Journal/YYYY-MM/YYYY-MM-DD|YYYY-MM-DD]]"
time: 08:14
url: https://weread.qq.com/web/bookDetail/...
tags:
  - 读书摘录
  - 待整理
---
```

说明：

- 当前不是所有 source note 都有 `source_id` 和 `title`
- 微信读书 note 的展示标题主要来自正文里的 `## 《书名》`
- 历史 note 可能仍是旧 frontmatter；批量操作时要容忍混合 schema
- `capture_status`
  - `full`：证据较完整
  - `partial`：证据不完整但可用
  - `metadata_only`：当前只有基础元信息

### 2. Daily Note 当前结构

`01_Daily` 由 Telegram compile 生成，典型结构如下：

```yaml
---
date: "[[02_Journal/YYYY-MM/YYYY-MM-DD|YYYY-MM-DD]]"
---
```

```markdown
## 体重记录
## 饮食记录
## 运动记录
## 生理期记录
## 闪念
```

说明：

- 实际出现哪些 section，取决于当天消息内容
- 饮食表格、体重提示、tracker 链接都可能由 compile 阶段插入

### 3. Journal Note 当前结构

```markdown
## 📥 今日收集
（飞书 / 微信读书写入）

## 💡 今日闪念
（指向 01_Daily 对应日期的闪念）

## 📝 今日思考
（用户手写）
```

说明：

- 飞书和微信读书都会写 `## 📥 今日收集`
- Telegram compile 会在存在闪念/饮食/运动时补 `01_Daily` 链接

### 4. Tag 索引文件

```yaml
---
type: tag
category: {分类名}
tag: {标签名}
---

## 相关笔记

- [[路径|标题]] `YYYY-MM-DD`
```

---

## 资源采集策略

MindForge 的采集不是“全自动”或“全手动”二选一，而是分层协作：

1. 自动采集优先
   - 能稳定自动抓的内容优先自动抓
   - 典型方式：Jina、yt-dlp、Telegram Bot API、Telegram Desktop export、微信读书 API
2. 手动补强高价值内容
   - 闭环平台或特别重要的内容，优先保留证据包
   - 典型方式：Web Clipper、高亮、截图、OCR、手写一句保存理由
3. 持续编译到知识层
   - 不把 source materials 当终点，后续继续编译到 `03_Main/`

平台建议：

- `Web / 微信公众号 / YouTube / X / 微信读书`
  优先自动采集
- `小红书 / 抖音`
  优先半自动证据包方案
- 自动抓不全但值得留的内容
  至少留下链接、标题或简介、可见文本、关键截图、保存理由

---

## Tag 规则

- `06_Tags/` 采用固定分类目录，不做平铺
- 文件命名统一为 `06_Tags/{分类}/{标签}.md`
- source note 的 tag 由本机 Codex 能力生成
- `./scripts/run.sh retag` 会重算所有 source note 的 tags，并重建 `06_Tags/`
- tag 应该是主题短语，不是平台词，不是单字，不是标点

当前固定分类：

- `AI与编程`
- `产品与设计`
- `方法与学习`
- `文学与诗歌`
- `历史与人文`
- `社会与性别`
- `情感与关系`
- `哲学与思考`
- `健康与生活`
- `待整理`

---

## 健康上下文

默认不要把使用者的个人诊断或健康隐私写进仓库。若本地使用者需要固定健康背景，优先放在 `.env` 的 `MINDFORGE_HEALTH_CONTEXT`，并在做体重反馈或健康建议时只作为语气和上下文参考。体重 tracker 当前默认以斤为单位；反馈时要考虑周期波动和情绪体验，语气保持温暖，不要过度强调单日数字，也不要做医疗诊断。

---

## 注意事项

- 不要展示 `.env` 内容，也不要回显 cookie / token
- 不要修改 `.obsidian/` 下的文件
- 不要在没有 frontmatter 的情况下创建 source note
- `04_Templates/` 是模板目录，不往里面写实际内容
- 所有脚本运行前都要求项目根目录存在 `.env`；如果用户报 `KeyError`，优先提醒检查 `.env`
- 微信读书失败时优先按当前实现区分：
  - 没拿到任何凭据：先登录网页版，再运行同步
  - 浏览器 cookie 失效：提示重新登录，必要时改在 Chrome 登录
  - 浏览器 cookie 读不到：再指导手动复制 `wr_skey`
- 默认不要主动手动新建 `01_Daily/`；优先走 Telegram raw -> compile。只有在用户明确要求、且该日期没有可用 Telegram 原始记录时，才用 `04_Templates/daily_note.md` 创建临时骨架
- 手动修改 `01_Daily/` 不会自动同步 tracker；如果用户提到手动改了体重、运动、生理期等，主动询问是否需要同步 `weight_tracker.md`、`exercise_tracker.md`、`period_tracker.md`，并直接帮他更新
- 清理 demo 数据时，执行以下操作：
  1. 删除所有 frontmatter 含 `tags: [demo]` 的文件
  2. 删除 `06_Tags/` 中指向这些笔记的条目
  3. 不删除 tracker 文件本身，只清除对应日期的数据行和图表点位
- 更新说明文档时，遵守当前分工：
  - `AGENTS.md` 写 AI 规则
  - `05_Index/00_Dashboard.md` 写用户操作
  - `05_Index/01_MindForge_系统说明.md` 写系统结构与设计思路
