---
type: readme
updated: 2026-04-08
---

# 03_Main 长期知识层

这里存放 MindForge 的长期知识层，而不是单纯的输出区。

## 目录分工

```text
03_Main/
├── Knowledge/   # 持续维护的主题页、概念页、长期判断
├── Essays/      # 成稿文章、对外表达、完整观点输出
├── Questions/   # 值得持续追问的问题页
└── 周回顾/       # 每周回顾
```

## 建议工作流

1. 新材料先进入 `00_Source Materials/` 或 `01_Daily/`
2. 判断去向：
   - 能归旧页就更新 `Knowledge`
   - 尚未形成判断但值得追问就进入 `Questions`
   - 明确要表达时再长成 `Essays`
3. 页面有实质变化后，同步更新 `05_Index/index.md`、`05_Index/log.md`、`05_Index/open_questions.md`

## 和其他文档的关系

- `05_Index/00_Dashboard.md`
  说明日常怎么使用整个系统。
- `05_Index/01_MindForge_系统说明.md`
  说明为什么分成这些层、当前脚本怎么把数据送到这里。
- `05_Index/index.md`
  负责导航当前已经存在的 Knowledge / Essays / Questions / 周回顾。
