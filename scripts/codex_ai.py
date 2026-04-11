#!/usr/bin/env python3
"""
Use the local Codex CLI as the structured AI backend for MindForge.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import urllib.parse

from utils import get_vault_path

VAULT = get_vault_path()
CODEX_BIN = shutil.which("codex") or "/Applications/Codex.app/Contents/Resources/codex"
MAX_CONTEXT_CHARS = 6000
DEFAULT_TIMEOUT = 300
DEFAULT_CODEX_MODEL = os.environ.get("MINDFORGE_CODEX_MODEL", "gpt-5.4-mini").strip()

ANALYZE_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "tags": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 4,
        },
        "summary": {"type": "string"},
    },
    "required": ["title", "tags", "summary"],
    "additionalProperties": False,
}

TAGS_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "tags": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 4,
        }
    },
    "required": ["tags"],
    "additionalProperties": False,
}

CATEGORY_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "category": {"type": "string"},
    },
    "required": ["category"],
    "additionalProperties": False,
}

TAG_CATEGORIES = [
    "AI与编程",
    "产品与设计",
    "方法与学习",
    "文学与诗歌",
    "历史与人文",
    "社会与性别",
    "情感与关系",
    "哲学与思考",
    "健康与生活",
    "待整理",
]

PLATFORM_TAG_STOPWORDS = {
    "其他",
    "小红书",
    "小红书笔记",
    "抖音",
    "抖音视频",
    "视频",
    "笔记",
    "分享",
    "内容",
    "文章",
    "网页",
    "公众号",
    "微信读书",
    "飞书",
}

ALLOWED_SHORT_TAGS = {"AI", "X", "API", "UI", "UX"}


def _env_truthy(name):
    value = str(os.environ.get(name, "")).strip().lower()
    return value in {"1", "true", "yes", "on"}


def codex_feature_enabled(feature=""):
    if feature and _env_truthy(f"MINDFORGE_USE_CODEX_{feature.upper()}"):
        return True
    return _env_truthy("MINDFORGE_USE_CODEX")


def _trim_context(text, limit=MAX_CONTEXT_CHARS):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n\n[内容已截断]"


def _clip_stderr(stderr_text, limit=1200):
    stderr_text = (stderr_text or "").strip()
    if len(stderr_text) <= limit:
        return stderr_text
    return stderr_text[:limit].rstrip() + " ..."


def _codex_model_args():
    if DEFAULT_CODEX_MODEL:
        return ["-m", DEFAULT_CODEX_MODEL]
    return []


def run_codex_structured(prompt, schema, timeout=DEFAULT_TIMEOUT):
    if not os.path.exists(CODEX_BIN):
        raise RuntimeError("codex CLI not found")

    with tempfile.TemporaryDirectory(prefix="mindforge_codex_") as tmpdir:
        schema_path = os.path.join(tmpdir, "schema.json")
        output_path = os.path.join(tmpdir, "output.json")
        with open(schema_path, "w", encoding="utf-8") as f:
            json.dump(schema, f, ensure_ascii=False)

        result = subprocess.run(
            [
                CODEX_BIN,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--cd",
                VAULT,
                *_codex_model_args(),
                "--output-schema",
                schema_path,
                "--output-last-message",
                output_path,
                "-",
            ],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "Codex analysis failed: "
                + (_clip_stderr(result.stderr) or f"exit code {result.returncode}")
            )

        with open(output_path, "r", encoding="utf-8") as f:
            return json.load(f)


def run_codex_text(prompt, timeout=DEFAULT_TIMEOUT):
    if not os.path.exists(CODEX_BIN):
        raise RuntimeError("codex CLI not found")

    with tempfile.TemporaryDirectory(prefix="mindforge_codex_") as tmpdir:
        output_path = os.path.join(tmpdir, "output.txt")
        result = subprocess.run(
            [
                CODEX_BIN,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--cd",
                VAULT,
                *_codex_model_args(),
                "--output-last-message",
                output_path,
                "-",
            ],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Codex text generation failed: "
                + (_clip_stderr(result.stderr) or f"exit code {result.returncode}")
            )
        with open(output_path, "r", encoding="utf-8") as f:
            return f.read().strip()


def normalize_tag(tag):
    tag = str(tag or "").strip()
    tag = tag.lstrip("#")
    tag = tag.replace("／", "/").replace("·", "").replace("•", "")
    tag = " ".join(tag.split())
    tag = tag.replace(" / ", "-").replace("/", "-").replace(" ", "-")
    tag = tag.strip("-_.,，。！？!?:：；;|")

    if not tag:
        return ""
    if tag in PLATFORM_TAG_STOPWORDS:
        return ""
    if tag in {"-", "--"}:
        return ""
    if len(tag) == 1 and tag not in ALLOWED_SHORT_TAGS:
        return ""
    return tag


def normalize_tags(tags, fallback=None):
    cleaned = []
    seen = set()
    for tag in tags or []:
        tag = normalize_tag(tag)
        if not tag or tag in seen:
            continue
        cleaned.append(tag)
        seen.add(tag)

    if cleaned:
        return cleaned[:4]

    fallback = fallback or ["待整理"]
    return fallback[:4]


def _heuristic_fallback_tags(title="", body="", source=""):
    candidates = []

    normalized_title = normalize_tag(title)
    if normalized_title and 2 <= len(normalized_title) <= 8:
        candidates.append(normalized_title)

    text = f"{title}\n{body}"
    keyword_map = [
        ("女性", "女性议题"),
        ("性别", "性别议题"),
        ("诗", "诗歌"),
        ("文学", "文学"),
        ("小说", "小说"),
        ("AI", "AI"),
        ("产品", "产品思维"),
        ("设计", "产品设计"),
        ("经济", "经济分析"),
        ("历史", "历史视角"),
        ("哲学", "哲学思考"),
        ("社会", "社会观察"),
        ("管理", "管理方法"),
        ("商业", "商业分析"),
    ]
    for needle, tag in keyword_map:
        if needle in text:
            candidates.append(tag)

    generic = ["读书摘录", "待整理"] if source == "微信读书" else ["待整理", "主题待定"]
    candidates.extend(generic)
    return normalize_tags(candidates, fallback=generic)


def _heuristic_title(text="", page_title="", page_content="", url=""):
    candidates = [page_title, text, page_content]
    for candidate in candidates:
        candidate = (candidate or "").strip()
        if not candidate:
            continue
        line = re.split(r"[\n\r]+", candidate)[0].strip()
        line = re.sub(r"https?://\S+", "", line).strip()
        line = re.sub(r"\s*[-|–—]\s*[^-|–—]{2,20}$", "", line).strip()
        line = re.sub(r"[^\w\u4e00-\u9fff\s\-]", " ", line)
        line = re.sub(r"\s+", " ", line).strip(" -")
        if line:
            return line[:24]

    parsed = urllib.parse.urlparse(url or "")
    if parsed.netloc:
        return parsed.netloc[:24]
    return "未命名笔记"


def _heuristic_summary(text="", page_content=""):
    source = (page_content or text or "").strip()
    if not source:
        return ""

    blocks = []
    for chunk in re.split(r"[\n\r]+", source):
        chunk = re.sub(r"\s+", " ", chunk).strip()
        if not chunk:
            continue
        if chunk.startswith("http"):
            continue
        blocks.append(chunk)
        if len(" ".join(blocks)) >= 120:
            break

    summary = " ".join(blocks).strip()
    if len(summary) > 140:
        summary = summary[:140].rstrip("，。；、,. ") + "…"
    return summary


def _heuristic_source_analysis(
    *,
    source="",
    text="",
    page_title="",
    page_content="",
    url="",
):
    title = _heuristic_title(
        text=text,
        page_title=page_title,
        page_content=page_content,
        url=url,
    )
    summary = _heuristic_summary(text=text, page_content=page_content)
    tags = _heuristic_fallback_tags(
        title=title,
        body="\n".join(part for part in (text, page_content, summary) if part),
        source=source,
    )
    return title, tags, summary


def heuristic_tag_category(tag):
    text = str(tag or "")
    if text == "待整理":
        return "待整理"
    rule_groups = [
        ("AI与编程", ["AI", "Agent", "Claude", "模型", "提示", "上下文", "系统", "编程", "开发", "工具", "工作流", "环境", "增量"]),
        ("产品与设计", ["产品", "设计", "交互", "渐进式披露"]),
        ("方法与学习", ["学习", "方法", "结构化", "管理", "读书摘录"]),
        ("文学与诗歌", ["文学", "诗", "词", "诗歌", "诗人", "苏轼"]),
        ("历史与人文", ["历史", "古典文明", "古代", "传统文化", "历史视角", "人文"]),
        ("社会与性别", ["女性", "性别", "社会", "数据偏差", "数据缺口"]),
        ("情感与关系", ["情感", "亲密关系", "关系", "心境"]),
        ("哲学与思考", ["哲学", "价值观", "存在", "人生", "思考"]),
        ("健康与生活", ["健康", "生活节奏"]),
    ]
    for category, keywords in rule_groups:
        if any(keyword in text for keyword in keywords):
            return category
    return None


def generate_tags(*, title="", source="", source_type="", body="", summary="", url=""):
    fallback = _heuristic_fallback_tags(title=title, body=body, source=source)
    if not codex_feature_enabled("tags"):
        return fallback

    prompt = textwrap.dedent(
        f"""
        你在为一个个人知识库生成主题标签。请只输出符合 JSON Schema 的结果。

        目标：
        - 生成 2 到 4 个“主题标签”
        - 标签应该是概念、主题、问题域、方法或领域，不是平台词
        - 优先使用 2 到 8 个字的中文短语，或稳定术语（如 AI、API、UI）
        - 不要输出单字标签，不要输出标点，不要输出“分享/视频/笔记/内容/网页/文章”这类空泛词
        - 不要把词拆碎，例如不要输出“心 / 理 / 情”这种结果
        - 如果内容来自阅读摘录，也优先输出书的主题，而不是“阅读”

        上下文：
        - 来源平台：{source}
        - 内容形态：{source_type}
        - 标题：{title}
        - 链接：{url}
        - 摘要：{summary}
        - 正文摘录：
        {_trim_context(body)}
        """
    ).strip()

    try:
        result = run_codex_structured(prompt, TAGS_SCHEMA)
    except Exception as exc:
        print(f"[warn] generate_tags fallback for {title or url}: {exc}", file=sys.stderr)
        return fallback
    return normalize_tags(result.get("tags", []), fallback=fallback)


def classify_tag_category(tag, note_titles=None):
    heuristic = heuristic_tag_category(tag)
    if heuristic:
        return heuristic
    if not codex_feature_enabled("tag_category"):
        return "待整理"

    note_titles = note_titles or []
    prompt = textwrap.dedent(
        f"""
        你在为个人知识库的标签做分类。请只输出符合 JSON Schema 的结果。

        固定分类：
        - AI与编程：AI、Agent、模型、代码、系统、提示工程、工作流自动化
        - 产品与设计：产品、交互、设计方法、设计哲学
        - 方法与学习：学习方法、读书方法、结构化方法、管理方法
        - 文学与诗歌：文学评论、古诗词、诗人、小说、诗歌
        - 历史与人文：历史、古典文明、传统文化、人文视角
        - 社会与性别：女性议题、性别偏见、社会观察、社会研究
        - 情感与关系：亲密关系、情感拉扯、相处模式
        - 哲学与思考：存在、价值观、人生思考、哲学问题
        - 健康与生活：健康、生活节奏、身体状态
        - 待整理：以上都不明显时再用

        标签：{tag}
        关联笔记标题：{", ".join(note_titles[:5])}
        """
    ).strip()

    try:
        result = run_codex_structured(prompt, CATEGORY_SCHEMA)
        category = str(result.get("category", "")).strip()
        if category in TAG_CATEGORIES:
            return category
    except Exception as exc:
        print(f"[warn] category fallback for {tag}: {exc}", file=sys.stderr)

    return "待整理"


def analyze_source_material(
    *,
    source="",
    source_type="",
    text="",
    page_title="",
    page_content="",
    url="",
):
    if not codex_feature_enabled("analyze"):
        return _heuristic_source_analysis(
            source=source,
            text=text,
            page_title=page_title,
            page_content=page_content,
            url=url,
        )

    prompt = textwrap.dedent(
        f"""
        你在为一个个人知识库生成结构化 source note。请只输出符合 JSON Schema 的结果。

        规则：
        - title：10 到 20 个字以内，简洁、可读、适合做文件名，不要带平台词，不要带标点尾巴
        - tags：2 到 4 个主题标签；必须是短语，不要单字，不要平台词，不要“笔记/视频/分享/内容”
        - summary：80 到 140 字，概括核心内容，不要空话
        - 如果已有页面标题足够好，可以沿用其意思，但要输出成更稳定的标题

        上下文：
        - 来源平台：{source}
        - 内容形态：{source_type}
        - 链接：{url}
        - 页面标题：{page_title}
        - 分享文本：
        {_trim_context(text, 2000)}

        - 抓取正文：
        {_trim_context(page_content)}
        """
    ).strip()

    result = run_codex_structured(prompt, ANALYZE_SCHEMA)
    title = str(result.get("title", "")).strip()
    tags = normalize_tags(result.get("tags", []))
    summary = str(result.get("summary", "")).strip()
    return title, tags, summary
