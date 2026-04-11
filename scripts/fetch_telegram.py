#!/usr/bin/env python3
"""
Fetch messages from Telegram → classify → save to MindForge.
Categories: 闪念 / 体重 / 饮食 / 生理期 / 运动
Health context can be configured locally with MINDFORGE_HEALTH_CONTEXT.
"""

import json
import os
import re
import sys
import calendar
import urllib.request
from datetime import datetime, timedelta

# ── Load env vars from .env ────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))
from utils import load_env, get_vault_path
from codex_ai import run_codex_text
load_env()

# ── Config ────────────────────────────────────────────────────────────────────
BOT_TOKEN   = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL_ID  = os.environ["TELEGRAM_CHANNEL_ID"]
VAULT       = get_vault_path()
DAILY       = os.path.join(VAULT, "01_Daily")
JOURNAL_DIR = os.path.join(VAULT, "02_Journal")
OFFSET_FILE = os.path.join(VAULT, "scripts/.telegram_last_update_id")
HEALTH_CONTEXT = os.environ.get("MINDFORGE_HEALTH_CONTEXT", "").strip()
# ─────────────────────────────────────────────────────────────────────────────

def daily_file(date_str):
    """Return filepath for a daily note, auto-creating month folder."""
    p = os.path.join(DAILY, date_str[:7], f"{date_str}.md")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p

def journal_file(date_str):
    """Return filepath for a journal note, auto-creating month folder."""
    p = os.path.join(JOURNAL_DIR, date_str[:7], f"{date_str}.md")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p

def daily_wikilink(date_str, anchor=None):
    """Wikilink to a daily note, e.g. [[01_Daily/2026-03/2026-03-28]]."""
    path = f"01_Daily/{date_str[:7]}/{date_str}"
    if anchor:
        return f"[[{path}#{anchor}|{date_str}]]"
    return f"[[{path}]]"

def journal_wikilink(date_str):
    """Wikilink to a journal note, e.g. [[02_Journal/2026-03/2026-03-28]]."""
    return f"[[02_Journal/{date_str[:7]}/{date_str}|{date_str}]]"

# Section order in fleeting note
SECTION_ORDER = ["体重记录", "饮食记录", "运动记录", "生理期记录", "闪念"]
SECTION_MAP = {
    "体重": "## 体重记录",
    "饮食": "## 饮食记录",
    "运动": "## 运动记录",
    "生理期": "## 生理期记录",
    "闪念": "## 闪念",
}


# ── Codex AI ──────────────────────────────────────────────────────────────────

def glm_call(prompt, max_tokens=300):
    return run_codex_text(prompt, timeout=max(120, min(600, max_tokens)))


def telegram_codex_enabled(feature=""):
    truthy = {"1", "true", "yes", "on"}
    falsey = {"0", "false", "no", "off"}
    value = str(os.environ.get("MINDFORGE_USE_CODEX", "")).strip().lower()
    feature_value = str(
        os.environ.get(f"MINDFORGE_USE_CODEX_TELEGRAM_{feature.upper()}", "")
    ).strip().lower()

    if feature_value in truthy:
        return True
    if feature_value in falsey:
        return False
    if value in truthy:
        return True
    if value in falsey:
        return False

    return feature == "classify"


FOOD_KEYWORDS = (
    "饭", "面", "粉", "粥", "包", "馒头", "面包", "青团", "黄团", "饭团", "米线",
    "米饭", "轻食", "鸡蛋", "蛋", "鱼", "虾", "汤", "菜", "白菜", "豌豆尖", "猪肝面",
    "鸡爪", "炖蛋", "萝卜糕", "姜母鸭", "椰子汁", "饮料", "酒", "鸡尾酒", "火鸡面",
)
FOOD_UNITS = ("个", "碗", "杯", "份", "片", "只", "根", "盒", "袋", "块", "盘")
MEAL_HINTS = ("早餐", "早饭", "午餐", "午饭", "晚餐", "晚饭", "夜宵", "宵夜", "中午", "晚上", "早上", "吃了", "喝了")
PERIOD_KEYWORDS = ("月经", "生理期", "姨妈", "经期", "白带")
REFLECTIVE_HINTS = (
    "觉得", "感觉", "心里", "复杂", "难受", "开心", "焦虑", "忍不住",
    "状态", "为什么", "其实", "感恩", "幸福", "委屈", "害怕",
)


def has_diet_signal(text):
    t = text.strip()
    if not t:
        return False
    lowered = t.lower()
    if any(word in lowered for word in MEAL_HINTS):
        return True
    if any(word in t for word in FOOD_KEYWORDS):
        return True
    if re.search(r'[一二两三四五六七八九十半\d]+(?:大)?(?:个|碗|杯|份|片|只|根|盒|袋|块|盘)', t):
        return True
    return False


def has_exercise_signal(text):
    t = text.strip().lower()
    if not t:
        return False
    exercise_keywords = (
        "跑步", "游泳", "瑜伽", "健身", "羽毛球", "散步", "走路", "徒步",
        "跳操", "普拉提", "力量训练", "力量", "骑车", "骑行", "拉伸", "训练",
    )
    if any(word in t for word in exercise_keywords):
        return True
    if re.search(r'(练了|做了|打卡|运动)\s*\d+\s*(分钟|min)', t):
        return True
    return False


def fallback_classify_message(text):
    return local_classify_message(text)["category"]


def _count_keyword_hits(text, keywords):
    return sum(1 for word in keywords if word in text)


def local_classify_message(text):
    t = text.strip()
    lowered = t.lower()

    if has_weight_signal(t):
        return {
            "category": "体重",
            "confidence": 0.99,
            "needs_model": False,
            "reason": "strong_weight_signal",
        }

    diet_score = 0
    food_hits = _count_keyword_hits(t, FOOD_KEYWORDS)
    meal_hits = _count_keyword_hits(lowered, MEAL_HINTS)
    unit_hits = len(re.findall(r'[一二两三四五六七八九十半\d]+(?:大)?(?:个|碗|杯|份|片|只|根|盒|袋|块|盘)', t))
    if meal_hits:
        diet_score += 2
    if food_hits:
        diet_score += min(food_hits, 2)
    if unit_hits:
        diet_score += 1
    if len(t) <= 10 and (food_hits or unit_hits):
        diet_score += 1
    if food_hits and unit_hits:
        diet_score += 1

    period_hits = _count_keyword_hits(lowered, PERIOD_KEYWORDS)
    period_score = period_hits * 3

    exercise_score = 0
    if has_exercise_signal(lowered):
        exercise_score += 3
        if re.search(r'\d+\s*(分钟|min|公里|km)', lowered):
            exercise_score += 1

    scores = {
        "饮食": diet_score,
        "生理期": period_score,
        "运动": exercise_score,
    }
    positives = [(cat, score) for cat, score in scores.items() if score > 0]
    positives.sort(key=lambda item: item[1], reverse=True)
    reflective_hits = _count_keyword_hits(lowered, REFLECTIVE_HINTS)

    if positives:
        top_category, top_score = positives[0]
        second_score = positives[1][1] if len(positives) > 1 else 0
        if len(positives) > 1 and top_score - second_score <= 1:
            return {
                "category": top_category,
                "confidence": 0.45,
                "needs_model": True,
                "reason": f"multiple_signals:{','.join(cat for cat, _ in positives[:2])}",
            }
        if reflective_hits and top_score <= 3:
            return {
                "category": top_category,
                "confidence": 0.48,
                "needs_model": True,
                "reason": f"mixed_reflection_with_{top_category}",
            }
        if top_score >= 4:
            return {
                "category": top_category,
                "confidence": 0.92,
                "needs_model": False,
                "reason": f"strong_{top_category}_signal",
            }
        return {
            "category": top_category,
            "confidence": 0.55,
            "needs_model": True,
            "reason": f"weak_{top_category}_signal",
        }

    if len(t) >= 12 or re.search(r'[，。！？!?；;]', t) or reflective_hits:
        return {
            "category": "闪念",
            "confidence": 0.8,
            "needs_model": False,
            "reason": "strong_reflection_signal",
        }

    return {
        "category": "闪念",
        "confidence": 0.35,
        "needs_model": True,
        "reason": "short_ambiguous_text",
    }


def classify_with_model(text):
    result = glm_call(
        f'将以下消息分类为 exactly one of: "闪念", "体重", "饮食", "生理期", "运动"\n'
        f'规则：\n'
        f'- 体重：明确提到体重数值\n'
        f'- 饮食：明确提到吃了什么食物\n'
        f'- 生理期：明确提到月经/生理期/白带相关\n'
        f'- 运动：明确提到做了什么运动项目（如跑步、游泳、瑜伽、健身）\n'
        f'- 闪念：日常想法、感受、社交活动、逛街、蹦迪等生活记录\n'
        f'只返回分类名。\n\n消息：{text[:200]}',
        max_tokens=10
    ).strip()
    if result == "体重" and not has_weight_signal(text):
        result = "闪念"
    if result not in ("闪念", "体重", "饮食", "生理期", "运动"):
        result = fallback_classify_message(text)
    return result


def _short_text_preview(text, limit=24):
    text = re.sub(r"\s+", " ", text.strip())
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def classify_message(text):
    text = text.strip()
    local = local_classify_message(text)
    if not local["needs_model"]:
        return local["category"]

    if not telegram_codex_enabled("classify"):
        return local["category"]

    print(
        f"  [classify→mini] {_short_text_preview(text)} "
        f"(reason={local['reason']}, confidence={local['confidence']:.2f})"
    )
    try:
        return classify_with_model(text)
    except Exception:
        return local["category"]


def summarize_fleeting(entries):
    return ""


def generate_weight_feedback(weight, weight_type,
                              morning_w=None, yesterday_morning_w=None,
                              delta=None, diet_records=None,
                              exercise_records=None, period_phase=None):
    context_parts = []
    if weight_type == "morning":
        context_parts.append(f"今天早重：{weight}斤")
        if yesterday_morning_w:
            diff = round(weight - yesterday_morning_w, 1)
            context_parts.append(f"昨天早重：{yesterday_morning_w}斤（变化{diff:+.1f}斤）")
    else:
        context_parts.append(f"今天晚重：{weight}斤")
        if morning_w:
            context_parts.append(f"今天早重：{morning_w}斤")
        if delta is not None:
            context_parts.append(f"早晚差值：{delta:+.1f}斤")
    if diet_records:
        context_parts.append(f"今天饮食：{'; '.join(diet_records)}")
    if exercise_records:
        context_parts.append(f"今天运动：{'; '.join(exercise_records)}")
    if period_phase:
        phase_context = f"当前生理周期阶段：{period_phase}"
        if HEALTH_CONTEXT:
            phase_context += f"（本地健康背景：{HEALTH_CONTEXT}）"
        context_parts.append(phase_context)
    context = "\n".join(context_parts)

    if not telegram_codex_enabled("weight"):
        if weight_type == "morning":
            if yesterday_morning_w is not None:
                diff = weight - yesterday_morning_w
                if diff <= 0:
                    return "比昨天更轻一点，继续稳稳保持就很好。"
                if diff <= 1:
                    return "有一点正常波动，别担心，继续清淡规律就好。"
            return "先看几天趋势就好，别被单日数字吓到。"

        if delta is not None:
            if delta <= 1:
                return "今天早晚差控制得不错，身体节奏挺稳的。"
            if delta <= 2:
                return "这个波动还在正常范围，晚上稍微清淡点就好。"
            return "今天可能吃得偏多或偏晚了，明天清淡一点就行。"

        return "今天先温柔观察身体状态，慢慢来就好。"

    try:
        health_context = HEALTH_CONTEXT or "未提供固定健康背景"
        return glm_call(
            f"你是一位温暖专业的健康反馈助手。健康背景：{health_context}。\n\n"
            f"数据：\n{context}\n\n"
            f"请给出一段简短（50字以内）的个性化反馈。只返回反馈文案本身，不要重复数据。\n"
            f"- 早重：关注趋势，结合周期给予鼓励\n"
            f"- 晚重：根据差值反馈（0~1斤=刚刚好 / 1~2斤=正常 / >2斤=明天清淡些）\n"
            f"- 始终温暖鼓励，结合饮食运动给建议，不要做医疗诊断",
            max_tokens=100
        )
    except Exception:
        if weight_type == "morning":
            if yesterday_morning_w is not None:
                diff = weight - yesterday_morning_w
                if diff <= 0:
                    return "比昨天更轻一点，继续稳稳保持就很好。"
                if diff <= 1:
                    return "有一点正常波动，别担心，继续清淡规律就好。"
            return "先看几天趋势就好，别被单日数字吓到。"

        if delta is not None:
            if delta <= 1:
                return "今天早晚差控制得不错，身体节奏挺稳的。"
            if delta <= 2:
                return "这个波动还在正常范围，晚上稍微清淡点就好。"
            return "今天可能吃得偏多或偏晚了，明天清淡一点就行。"

        return "今天先温柔观察身体状态，慢慢来就好。"


# ── Weight helpers ────────────────────────────────────────────────────────────

def detect_weight_type(text, time_str=None):
    """Detect whether a weight is morning or evening.

    Args:
        text: The message text.
        time_str: Optional time string in "HH:MM" format. Used to infer
                  morning/evening when the text doesn't explicitly say.
    """
    t = text.lower()
    if any(k in t for k in ("早", "晨", "起床", "空腹")):
        return "morning"
    if any(k in t for k in ("晚", "睡前", "饭后", "晚上")):
        return "evening"
    # Infer from message time: >= 15:00 considered evening, otherwise morning
    if time_str:
        try:
            hour = int(time_str.split(":")[0])
            if hour >= 15:
                return "evening"
        except (ValueError, IndexError):
            pass
    return "morning"


def extract_weight(text):
    if not has_weight_signal(text):
        return None
    m = re.search(r'(\d{2,3}[\.,]\d+|\d{2,3})\s*(kg|公斤|千克|斤)?', text, re.IGNORECASE)
    if not m:
        return None
    w = float(m.group(1).replace(',', '.'))
    unit = (m.group(2) or "").lower()
    if unit in ("kg", "公斤", "千克"):
        w = round(w * 2, 1)
    return w


def has_weight_signal(text):
    """Return True if the text plausibly refers to body weight."""
    t = text.strip().lower()
    if not t:
        return False

    # Pure numeric messages in this channel are treated as weight entries.
    if re.fullmatch(r'\d{2,3}(?:[\.,]\d+)?\s*(?:kg|公斤|千克|斤)?', t, re.IGNORECASE):
        return True

    explicit_keywords = ("体重", "早重", "晚重", "晨重", "斤", "kg", "公斤", "千克")
    if any(k in t for k in explicit_keywords):
        return True

    timing_keywords = ("今早", "早上", "早晨", "晨起", "起床", "空腹", "今晚", "晚上", "睡前", "饭后")
    if any(k in t for k in timing_keywords) and re.search(r'\d{2,3}(?:[\.,]\d+)?', t):
        return True

    return False


def delta_color(delta):
    if delta is None:
        return ""
    if delta <= 0:
        return "🔵"
    if delta <= 1:
        return "🟢"
    if delta <= 2:
        return "🟡"
    return "🔴"


def estimate_period_phase(date_str, data):
    """Estimate phase from last record: same phase, day + 1."""
    last = find_last_period_record(data, date_str[:7], int(date_str[8:10]))
    if not last:
        return None
    _, _, info = last
    phase = info.get("phase", "")
    phase_day = info.get("phase_day", "")
    phase_name = re.sub(r'第.*$', '', phase)
    if not phase_name or phase_name == "-":
        return None
    if phase_day:
        try:
            next_day = int(phase_day) + 1
            return f"{phase_name}第{next_day}天"
        except ValueError:
            pass
    return phase_name


# ── Telegram API ──────────────────────────────────────────────────────────────

def api(method, params=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    with urllib.request.urlopen(url) as r:
        return json.loads(r.read())


def load_offset():
    if os.path.exists(OFFSET_FILE):
        return int(open(OFFSET_FILE).read().strip())
    return 0


def save_offset(offset_id):
    os.makedirs(os.path.dirname(OFFSET_FILE), exist_ok=True)
    open(OFFSET_FILE, "w").write(str(offset_id))


def collect_live_updates():
    """Drain all pending channel posts since the last saved offset.

    Telegram's getUpdates only returns the earliest 100 unconfirmed updates
    per call, so we keep paging until the server queue is empty.
    """
    webhook_info = api("getWebhookInfo").get("result", {})
    if webhook_info.get("url"):
        raise RuntimeError(
            "Telegram webhook 已启用，Bot API 的 getUpdates 无法与 webhook 同时使用。"
            "请先删除 webhook，或改用 webhook 模式采集。"
        )

    offset = load_offset()
    by_date = {}
    cats_by_date = {}
    weight_by_date = {}
    period_by_date = {}
    exercise_by_date = {}
    total_updates = 0

    while True:
        params = {
            "limit": "100",
            # Restrict to channel posts so unrelated bot traffic doesn't
            # consume the update queue or confuse classification.
            "allowed_updates": json.dumps(["channel_post"]),
        }
        if offset:
            params["offset"] = str(offset)

        resp = api("getUpdates", params)
        updates = resp.get("result", [])
        if not updates:
            break

        total_updates += len(updates)

        for update in updates:
            offset = update["update_id"] + 1
            post = update.get("channel_post")
            if not post or str(post["chat"]["id"]) != CHANNEL_ID:
                continue

            ts = post["date"]
            ds = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
            ts_str = datetime.fromtimestamp(ts).strftime("%H:%M")
            text = post.get("text", post.get("caption", ""))
            if not text:
                continue

            category = classify_message(text)
            by_date.setdefault(ds, []).append((ts_str, category, text))
            cats_by_date.setdefault(ds, set()).add(category)

            if category == "体重":
                wt = detect_weight_type(text, ts_str)
                w = extract_weight(text)
                if w:
                    weight_by_date.setdefault(ds, []).append((wt, w))
            if category == "生理期":
                period_by_date[ds] = text
            if category == "运动":
                exercise_by_date.setdefault(ds, []).append(text)

        # Persist progress after each page so an interrupted run can resume.
        save_offset(offset)

        if len(updates) < 100:
            break

    return total_updates, by_date, cats_by_date, weight_by_date, period_by_date, exercise_by_date


# ── Fleeting note ─────────────────────────────────────────────────────────────

def read_today_section(date_str, category):
    filepath = daily_file(date_str)
    if not os.path.exists(filepath):
        return []
    content = open(filepath).read()
    section_header = SECTION_MAP.get(category)
    if not section_header or section_header not in content:
        return []
    start = content.index(section_header) + len(section_header)
    rest = content[start:]
    next_sec = re.search(r'\n## ', rest)
    section_text = rest[:next_sec.start()] if next_sec else rest
    return [m.group(1) for m in re.finditer(r'\*\*\d{2}:\d{2}\*\*　(.+)', section_text)]


def _section_persisted_lines(section_name, content):
    marker = f"## {section_name}"
    if marker not in content:
        return []
    start = content.index(marker) + len(marker)
    rest = content[start:]
    next_sec = re.search(r'\n## ', rest)
    section_text = rest[:next_sec.start()] if next_sec else rest
    kept = []
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r'^\*\*\d{2}:\d{2}\*\*　', line):
            kept.append(line)
            continue
        if section_name == "体重记录":
            if line.startswith("> "):
                kept.append(line)
            continue
        if section_name in ("运动记录", "生理期记录"):
            if line.startswith("[["):
                kept.append(line)
            continue
    return kept


def rebuild_fleeting(date_str, sections_data, summary_text=None):
    """Rebuild the entire fleeting note in correct section order."""
    filepath = daily_file(date_str)
    os.makedirs(DAILY, exist_ok=True)

    lines = [f'---\ndate: "{journal_wikilink(date_str)}"\n---']

    for i, section_name in enumerate(SECTION_ORDER):
        items = sections_data.get(section_name, [])
        if not items:
            continue
        # 2 blank lines between sections
        if lines[-1] != '---':
            lines.append("")
            lines.append("")
        lines.append(f"## {section_name}")
        for item in items:
            lines.append(item)

    content = "\n".join(lines) + "\n"
    open(filepath, "w").write(content)


def append_to_fleeting(date_str, time_str, category, text):
    """Legacy append - kept for compatibility but main flow uses rebuild."""
    section_key = SECTION_MAP.get(category, "## 闪念").replace("## ", "")
    filepath = daily_file(date_str)
    os.makedirs(DAILY, exist_ok=True)

    if not os.path.exists(filepath):
        with open(filepath, "w") as f:
            f.write(f'---\ndate: "{journal_wikilink(date_str)}"\n---')

    content = open(filepath).read()
    section_header = SECTION_MAP.get(category, "## 闪念")

    if section_header not in content:
        content += f"\n\n{section_header}"

    entry = f"\n**{time_str}**　{text}"
    idx = content.index(section_header) + len(section_header)
    after = content[idx:]
    next_sec = re.search(r'\n## ', after)
    if next_sec:
        insert_pos = idx + next_sec.start()
        content = content[:insert_pos] + entry + content[insert_pos:]
    else:
        content += entry

    open(filepath, "w").write(content)
    print(f"  [{category}] → {date_str}.md ({time_str})")


def insert_after_section_header(filepath, section_header, text):
    """Insert text right after a section header, before next section."""
    content = open(filepath).read()
    if section_header not in content:
        return
    idx = content.index(section_header) + len(section_header)
    after = content[idx:]
    next_sec = re.search(r'\n## ', after)
    if next_sec:
        insert_pos = idx + next_sec.start()
        content = content[:insert_pos] + f"\n{text}" + content[insert_pos:]
    else:
        content += "\n" + text
    open(filepath, "w").write(content)


def clear_weight_feedback_block(filepath):
    """Remove previously generated weight callout blocks from the weight section."""
    if not os.path.exists(filepath):
        return

    content = open(filepath).read()
    section_header = "## 体重记录"
    if section_header not in content:
        return

    start = content.index(section_header) + len(section_header)
    rest = content[start:]
    next_sec = re.search(r'\n## ', rest)
    section_text = rest[:next_sec.start()] if next_sec else rest

    cleaned_lines = []
    skipping_callout = False
    for line in section_text.splitlines():
        if line.startswith("> [!tip] 体重小提示"):
            skipping_callout = True
            continue
        if skipping_callout and line.startswith("> "):
            continue
        if skipping_callout and not line.strip():
            continue
        skipping_callout = False
        cleaned_lines.append(line)

    cleaned_section = "\n".join(cleaned_lines).rstrip()
    rebuilt = content[:start]
    if cleaned_section:
        rebuilt += "\n" + cleaned_section
    if next_sec:
        rebuilt += rest[next_sec.start():]

    if rebuilt != content:
        open(filepath, "w").write(rebuilt)


def append_weight_feedback_to_fleeting(date_str, delta_str, feedback):
    filepath = daily_file(date_str)
    if not os.path.exists(filepath):
        return

    lines = ["> [!tip] 体重小提示"]
    if delta_str:
        try:
            dv = float(delta_str.replace('+', ''))
            color = delta_color(dv)
        except ValueError:
            color = ""
        lines.append(f"> 早晚差值：{delta_str} {color}")

    if feedback:
        lines.append(f"> {feedback}")

    lines.append(f"> 📊 [[02_Journal/weight_tracker#{date_str[:7]}|体重追踪趋势图]]")
    insert_after_section_header(filepath, "## 体重记录", "\n".join(lines))


# ── Diet summary ──────────────────────────────────────────────────────────────

def ai_build_diet_table(diet_entries):
    """Use the local Codex backend to extract structured diet data and build table.
    diet_entries: list of (time_str, text) tuples.
    """
    if not diet_entries:
        return ""

    if not telegram_codex_enabled("diet"):
        return build_diet_table_heuristic(diet_entries)

    entries_text = "\n".join(f"- [{t}] {text}" for t, text in diet_entries)
    prompt = f"""分析以下饮食记录，提取每条记录中的食物信息，返回 JSON。

规则：
- 餐次：早餐 / 午餐 / 晚餐 / 零食
  - 优先根据文本中的关键词判断（早上/早餐/午饭/晚餐等）
  - 如果文本没有明确提到餐次，根据发送时间推断：6-10点→早餐，11-14点→午餐，17-23点→晚餐，其他→零食
- 内容：食物名 × 数量+单位，多个食物用；分隔，如：抹茶面包 × 1个；牛奶 × 1杯
  - 仔细辨别每个数量修饰词属于哪个食物，不要把前一个食物的数量错误地分配给后一个
  - 示例："一碗玉米排骨汤 三分之二大碗麻婆豆腐饭 很小的半只炸鸡" → 玉米排骨汤 × 1大碗；麻婆豆腐饭 × 2/3大碗；炸鸡 × 很小的半只
  - 数量中的中文分数统一转为阿拉伯数字分数：三分之二→2/3，三分之一→1/3，四分之一→1/4，四分之三→3/4，半/二分之一→1/2，以此类推
- 感受：提取吃完这餐或这些食物后的感受（如"好饱"、"太罪恶了"、"很满足"），没有则为空字符串

返回格式：
{{"meals": [
  {{"餐次": "早餐", "内容": "抹茶面包 × 1个", "感受": ""}},
  {{"餐次": "午餐", "内容": "烤面筋 × 1个；羊汤面 × 1大碗", "感受": "好饱，很好吃"}}
]}}

只返回 JSON，不要其他内容。

饮食记录（[时间] 内容）：
{entries_text}"""

    try:
        raw = glm_call(prompt, max_tokens=500)
        raw = re.sub(r"^```json\s*|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        result = json.loads(raw)
        meals = result.get("meals", [])
    except Exception as e:
        print(f"  AI diet table failed: {e}")
        meals = []
        for text in diet_entries:
            meals.append({"餐次": "其他", "内容": text[:30], "感受": ""})

    table = "| 餐次 | 内容 | 感受 |\n| --- | --- | --- |\n"
    _CN_FRACTIONS = {
        "十分之一": "1/10", "十分之二": "2/10", "十分之三": "3/10",
        "五分之一": "1/5", "五分之二": "2/5", "五分之三": "3/5", "五分之四": "4/5",
        "四分之一": "1/4", "四分之三": "3/4",
        "三分之一": "1/3", "三分之二": "2/3",
        "二分之一": "1/2", "半": "1/2",
    }
    def _normalize_fractions(s):
        for cn, ar in _CN_FRACTIONS.items():
            s = s.replace(cn, ar)
        return s

    meal_order = {"早餐": 0, "午餐": 1, "晚餐": 2, "零食": 3}
    deduped_meals = []
    seen = set()
    for meal in meals:
        key = (
            meal.get("餐次", ""),
            _normalize_fractions(meal.get("内容", "-")),
            meal.get("感受", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped_meals.append(meal)

    deduped_meals.sort(key=lambda m: meal_order.get(m.get("餐次", ""), 9))

    merged_meals = []
    for meal in deduped_meals:
        meal_name = meal.get("餐次", "其他")
        content = _normalize_fractions(meal.get("内容", "-"))
        feeling = meal.get("感受", "")
        if merged_meals and merged_meals[-1]["餐次"] == meal_name:
            prev = merged_meals[-1]
            existing_parts = [part.strip() for part in prev["内容"].split("；") if part.strip()]
            if content not in existing_parts:
                prev["内容"] = prev["内容"] + ("；" if prev["内容"] else "") + content
            if feeling and feeling not in prev["感受"]:
                prev["感受"] = (prev["感受"] + "；" if prev["感受"] else "") + feeling
            continue
        merged_meals.append({"餐次": meal_name, "内容": content, "感受": feeling})

    for m in merged_meals:
        content = _normalize_fractions(m.get('内容', '-'))
        table += f"| {m.get('餐次', '其他')} | {content} | {m.get('感受', '')} |\n"
    return table


def infer_diet_meal(time_str, text):
    lowered = text.lower()
    if any(word in lowered for word in ("早餐", "早饭", "今早", "早上")):
        return "早餐"
    if any(word in lowered for word in ("午餐", "午饭", "中午")):
        return "午餐"
    if any(word in lowered for word in ("晚餐", "晚饭", "晚上")):
        return "晚餐"
    if any(word in lowered for word in ("夜宵", "宵夜")):
        return "零食"

    try:
        hour = int((time_str or "00:00").split(":")[0])
    except (ValueError, IndexError):
        hour = 0

    if 6 <= hour <= 10:
        return "早餐"
    if 11 <= hour <= 14:
        return "午餐"
    if 17 <= hour <= 23:
        return "晚餐"
    return "零食"


def extract_diet_feeling(text):
    feelings = [
        "很饱，很有安全感",
        "很有安全感",
        "好饱，很好吃",
        "好饱",
        "很饱",
        "太饱了",
        "很满足",
        "满足",
        "好吃",
        "很好吃",
        "罪恶",
        "撑",
        "开心",
    ]
    found = []
    for phrase in feelings:
        if phrase in text and phrase not in found:
            found.append(phrase)
    return "；".join(found)


def normalize_diet_content(text, feeling=""):
    content = text.strip()
    content = re.sub(r'^(今天|今日|刚刚)?\s*(早餐|早饭|午餐|午饭|晚餐|晚饭|夜宵|宵夜|早上|中午|晚上)\s*[:：]?\s*', "", content)
    content = re.sub(r'[。！？!?]+', " ", content)
    content = re.sub(r'[，,、]+', "；", content)
    content = re.sub(
        r'\s+(?=[一二两三四五六七八九十半\d/]+(?:大|小)?(?:个|碗|杯|份|片|只|根|盒|袋|块|盘|串|勺))',
        "；",
        content,
    )
    if feeling:
        for phrase in feeling.split("；"):
            content = content.replace(phrase, " ")
    content = re.sub(r'\s*；\s*', "；", content)
    content = re.sub(r'\s+', " ", content).strip(" ；")
    return content or text.strip()


def build_diet_table_heuristic(diet_entries):
    meals = []
    for time_str, text in diet_entries:
        feeling = extract_diet_feeling(text)
        meals.append(
            {
                "餐次": infer_diet_meal(time_str, text),
                "内容": normalize_diet_content(text, feeling=feeling),
                "感受": feeling,
            }
        )

    meal_order = {"早餐": 0, "午餐": 1, "晚餐": 2, "零食": 3}
    merged = []
    for meal in sorted(meals, key=lambda m: meal_order.get(m["餐次"], 9)):
        if merged and merged[-1]["餐次"] == meal["餐次"]:
            prev = merged[-1]
            if meal["内容"] and meal["内容"] not in prev["内容"]:
                prev["内容"] = f"{prev['内容']}；{meal['内容']}" if prev["内容"] else meal["内容"]
            if meal["感受"] and meal["感受"] not in prev["感受"]:
                prev["感受"] = f"{prev['感受']}；{meal['感受']}" if prev["感受"] else meal["感受"]
            continue
        merged.append(meal)

    table = "| 餐次 | 内容 | 感受 |\n| --- | --- | --- |\n"
    for meal in merged:
        table += f"| {meal['餐次']} | {meal['内容']} | {meal['感受']} |\n"
    return table


# ── Weight tracker ────────────────────────────────────────────────────────────

def _daily_link(date_str):
    """Wikilink to daily note for use in tracker tables."""
    return f"[[01_Daily/{date_str[:7]}/{date_str}\\|{date_str}]]"

# Matches plain date or wikilink date in table cell
_DATE_CELL = r'(?:\[\[01_Daily/\d{4}-\d{2}/)?(\d{4}-\d{2}-\d{2})(?:\\?\|\d{4}-\d{2}-\d{2})?\]\]?'


def read_weight_data():
    tracker_path = os.path.join(JOURNAL_DIR, "weight_tracker.md")
    data = {}
    if not os.path.exists(tracker_path):
        return data
    content = open(tracker_path).read()
    row_patterns = [
        re.compile(
            rf'^\|\s*{_DATE_CELL}\s*\|\s*([\d.]+|-)\s*\|\s*[^|]*\|\s*[^|]*\|\s*([\d.]+|-)\s*\|\s*([^|]*)\|\s*[^|]*\|\s*$'
        ),
        re.compile(
            rf'^\|\s*{_DATE_CELL}\s*\|\s*([\d.]+|-)\s*\|\s*[^|]*\|\s*([\d.]+|-)\s*\|\s*([^|]*)\|\s*[^|]*\|\s*$'
        ),
    ]
    for line in content.splitlines():
        for pattern in row_patterns:
            m = pattern.match(line)
            if not m:
                continue
            date = m.group(1)
            mw = float(m.group(2)) if m.group(2) != '-' else None
            ew = float(m.group(3)) if m.group(3) != '-' else None
            delta_str = m.group(4).strip()
            data[date] = {"morning": mw, "evening": ew, "delta": delta_str}
            break
    return data


def _change_direction_dot(diff):
    if diff > 0:
        return "📈"
    if diff < 0:
        return "📉"
    return "➖"


def _weight_day_metrics(sorted_dates, data, date_str):
    """Compute per-day weight display fields shared by table and calendar."""
    entry = data[date_str]
    morning = entry.get("morning")
    evening = entry.get("evening")
    delta_str = entry.get("delta", "")

    status_icon = ""
    if delta_str:
        try:
            status_icon = delta_color(float(delta_str.replace("+", "")))
        except ValueError:
            status_icon = ""

    morning_change = ""
    change_marker = ""
    if morning is not None:
        idx = sorted_dates.index(date_str)
        for prev_d in reversed(sorted_dates[:idx]):
            prev_morning = data[prev_d].get("morning")
            if prev_morning is None:
                continue
            diff = round(morning - prev_morning, 1)
            morning_change = f"{diff:+.1f}"
            change_marker = _change_direction_dot(diff)
            break

    return {
        "morning_str": f"{morning}" if morning is not None else "-",
        "evening_str": f"{evening}" if evening is not None else "-",
        "delta_str": delta_str,
        "status_icon": status_icon,
        "morning_change": morning_change,
        "change_marker": change_marker,
    }


def _weight_table(dates, data):
    """Build a weight record table for given dates."""
    table = "| 日期 | 早重(斤) | 早重变化 | 变化方向 | 晚重(斤) | 日内波动(斤) | 日内波动状态 |\n| --- | --- | --- | --- | --- | --- | --- |\n"
    sorted_dates = sorted(dates)
    for d in reversed(sorted_dates):
        metrics = _weight_day_metrics(sorted_dates, data, d)
        table += (
            f"| {_daily_link(d)} | {metrics['morning_str']} | {metrics['morning_change']} "
            f"| {metrics['change_marker']} | {metrics['evening_str']} | {metrics['delta_str']} "
            f"| {metrics['status_icon']} |\n"
        )
    return table


def _weight_chart(dates, data):
    """Build a mermaid chart for given dates."""
    chart_dates = [d for d in dates if data[d].get("morning")]
    if not chart_dates:
        return "```mermaid\n\n```"
    x_labels = ", ".join(f'"{d[5:]}"' for d in chart_dates)
    y_values = ", ".join(str(data[d]["morning"]) for d in chart_dates)
    all_mw = [data[d]["morning"] for d in chart_dates]
    min_w, max_w = min(all_mw) - 2, max(all_mw) + 2
    return (f"```mermaid\nxychart-beta\n"
            f'    title "早重趋势（斤）"\n'
            f'    x-axis [{x_labels}]\n'
            f'    y-axis "斤" {min_w:.0f} --> {max_w:.0f}\n'
            f"    line [{y_values}]\n```")


def _weight_calendar(ym, dates, data):
    """Build a calendar view with per-day direction and intra-day status markers."""
    year, month = int(ym[:4]), int(ym[5:7])
    cal = calendar.monthcalendar(year, month)
    sorted_dates = sorted(dates)
    dates_by_day = {int(d[-2:]): d for d in sorted_dates}

    parts = ["| 一 | 二 | 三 | 四 | 五 | 六 | 日 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for week in cal:
        cells = []
        for day in week:
            if day == 0:
                cells.append(" ")
                continue

            date_str = dates_by_day.get(day)
            if not date_str:
                cells.append(f" {day} ⬜ ")
                continue

            metrics = _weight_day_metrics(sorted_dates, data, date_str)
            markers = []
            if metrics["change_marker"]:
                markers.append(metrics["change_marker"])
            if metrics["status_icon"]:
                markers.append(metrics["status_icon"])

            if markers:
                cells.append(f" {day} {' '.join(markers)} ")
            else:
                cells.append(f" {day} ")
        parts.append("|" + "|".join(cells) + "|")
    return "\n".join(parts)


def write_weight_tracker(data):
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    tracker_path = os.path.join(JOURNAL_DIR, "weight_tracker.md")
    sorted_dates = sorted(data.keys())

    # Overall trend
    overall_chart = _weight_chart(sorted_dates, data)
    overall_table = _weight_table(sorted_dates, data)

    # Monthly trend: group by YYYY-MM
    months = {}
    for d in sorted_dates:
        ym = d[:7]
        months.setdefault(ym, []).append(d)

    monthly_parts = []
    monthly_legend = (
        "变化方向：📈 上升　📉 下降　➖ 持平\n"
        "日内波动状态：🔵 回落/持平　🟢 小波动　🟡 波动偏大　🔴 波动较大"
    )
    for ym in sorted(months.keys(), reverse=True):
        month_dates = months[ym]
        monthly_chart = _weight_chart(month_dates, data)
        monthly_calendar = _weight_calendar(ym, month_dates, data)
        monthly_table = _weight_table(month_dates, data)
        monthly_parts.append(
            f"### {ym}\n\n"
            f"{monthly_chart}\n\n"
            f"#### 月历\n\n{monthly_calendar}\n\n"
            f"#### 明细\n\n{monthly_table}"
        )

    monthly_section = "\n\n".join(monthly_parts)

    content = (f"---\ntype: tracker\n---\n\n"
               f"## 总趋势\n\n{overall_chart}\n\n"
               f"## 月度趋势\n\n{monthly_legend}\n\n{monthly_section}\n")
    open(tracker_path, "w").write(content)


def update_weight_tracker(date_str, weight, weight_type):
    data = read_weight_data()
    yesterday = (datetime.strptime(date_str, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")

    if date_str not in data:
        data[date_str] = {"morning": None, "evening": None, "delta": ""}

    diet_records = read_today_section(date_str, "饮食")
    exercise_records = read_today_section(date_str, "运动")
    period_phase = estimate_period_phase(date_str, read_period_data())

    if weight_type == "morning":
        data[date_str]["morning"] = weight
        yesterday_mw = data.get(yesterday, {}).get("morning")
        feedback = generate_weight_feedback(
            weight, "morning",
            yesterday_morning_w=yesterday_mw,
            diet_records=diet_records or None,
            exercise_records=exercise_records or None,
            period_phase=period_phase
        )
        # Clear stale generated callouts before rewriting today's weight feedback.
        clear_weight_feedback_block(daily_file(date_str))
        append_weight_feedback_to_fleeting(date_str, "", feedback)
    elif weight_type == "evening":
        data[date_str]["evening"] = weight
        morning_w = data[date_str].get("morning")
        delta = round(weight - morning_w, 1) if morning_w else None
        delta_str = f"{delta:+.1f}" if delta is not None else ""
        data[date_str]["delta"] = delta_str
        feedback = generate_weight_feedback(
            weight, "evening",
            morning_w=morning_w, delta=delta,
            diet_records=diet_records or None,
            exercise_records=exercise_records or None,
            period_phase=period_phase
        )
        clear_weight_feedback_block(daily_file(date_str))
        append_weight_feedback_to_fleeting(date_str, delta_str, feedback)
    else:
        data[date_str]["morning"] = weight

    write_weight_tracker(data)
    print(f"  ⚖ weight_tracker.md: {date_str} {weight_type}={weight}斤")


# ── Period tracker ────────────────────────────────────────────────────────────

PHASE_COLORS = {"月经期": "🔴", "卵泡期": "🟢", "排卵期": "🟡", "黄体期": "🔵"}


def read_period_data():
    """Read period data from tracker table. Returns {YM: {day: {note, phase, phase_day, cycle_day}}}."""
    tracker_path = os.path.join(JOURNAL_DIR, "period_tracker.md")
    if not os.path.exists(tracker_path):
        return {}
    content = open(tracker_path).read()
    data = {}
    _DATE_SPLIT = r'(?:\[\[01_Daily/\d{4}-\d{2}/)?(\d{4}-\d{2})-(\d{2})(?:\\?\|\d{4}-\d{2}-\d{2})?\]\]?'
    for m in re.finditer(
        rf'\|\s*{_DATE_SPLIT}\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|',
        content
    ):
        ym = m.group(1)
        day = int(m.group(2))
        data.setdefault(ym, {})[day] = {
            "phase": m.group(3).strip() or "-",
            "phase_day": m.group(4).strip(),
            "cycle_day": m.group(5).strip(),
        }
    return data


def find_last_period_record(data, before_ym=None, before_day=None):
    """Find the most recent period record before a given date.
    Returns (ym, day, info) or None."""
    candidates = []
    for ym, days in data.items():
        for day, info in days.items():
            if before_ym and before_day:
                if (ym, day) >= (before_ym, before_day):
                    continue
            candidates.append((ym, day, info))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[-1]


def compute_cycle_day(date_str, data):
    """Compute cycle day: days since last menstrual period start + 1."""
    for ym in sorted(data.keys(), reverse=True):
        for day in sorted(data[ym].keys(), reverse=True):
            phase = data[ym][day].get("phase", "")
            if "月经期" in phase:
                phase_day = data[ym][day].get("phase_day", "")
                if phase_day in ("1", ""):
                    year, month = int(ym[:4]), int(ym[5:7])
                    start = datetime(year, month, day)
                    current = datetime.strptime(date_str, "%Y-%m-%d")
                    delta = (current - start).days
                    if delta < 0:
                        return ""
                    return str(delta + 1)
    return ""


def compute_phase_day(phase_str):
    """Extract phase day number from phase string like '排卵期第1天' or '第一天'."""
    m = re.search(r'第(\d+)天', phase_str)
    if m:
        return m.group(1)
    cn = {'一': '1', '二': '2', '三': '3', '四': '4', '五': '5',
          '六': '6', '七': '7', '八': '8', '九': '9', '十': '10'}
    m = re.search(r'第([一二三四五六七八九十]+)天', phase_str)
    if m:
        return cn.get(m.group(1), "")
    return ""


def write_period_tracker(data):
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    tracker_path = os.path.join(JOURNAL_DIR, "period_tracker.md")

    parts = ["---\ntype: tracker\n---\n",
             "🔴 月经期　🟢 卵泡期　🟡 排卵期　🔵 黄体期　⬜ 无记录\n"]

    for ym in sorted(data.keys(), reverse=True):
        year, month = int(ym[:4]), int(ym[5:7])
        parts.append(f"\n## {ym}\n")

        # Calendar grid
        cal = calendar.monthcalendar(year, month)
        period_days = data[ym]
        parts.append("| 一 | 二 | 三 | 四 | 五 | 六 | 日 |")
        parts.append("| --- | --- | --- | --- | --- | --- | --- |")
        for week in cal:
            cells = []
            for day in week:
                if day == 0:
                    cells.append("  ")
                elif day in period_days:
                    phase = period_days[day].get("phase", "")
                    color = ""
                    for phase_name, emoji in PHASE_COLORS.items():
                        if phase_name in phase:
                            color = emoji
                            break
                    cells.append(f" {day} {color} " if color else f" {day} ● ")
                else:
                    cells.append(f" {day} ⬜ ")
            parts.append("|" + "|".join(cells) + "|")

        # Table
        parts.append(f"\n### 记录\n")
        parts.append("| 日期 | 阶段 | 阶段天数 | 周期天数 |")
        parts.append("| --- | --- | --- | --- |")
        for day in sorted(period_days.keys(), reverse=True):
            info = period_days[day]
            d = f"{ym}-{day:02d}"
            phase_display = re.sub(r'第.*$', '', info.get('phase', '-'))
            parts.append(
                f"| {_daily_link(d)} | {phase_display} "
                f"| {info.get('phase_day', '')} | {info.get('cycle_day', '')} |"
            )

    open(tracker_path, "w").write("\n".join(parts) + "\n")


def auto_extend_period_tracker(date_str):
    """Auto-extend period tracker for dates with no explicit period message."""
    data = read_period_data()
    year, month, day = date_str.split("-")
    ym = f"{year}-{month}"
    day_int = int(day)

    if day_int in data.get(ym, {}):
        return

    last = find_last_period_record(data, ym, day_int)
    if not last:
        return

    _, _, last_info = last
    phase = estimate_period_phase(date_str, data)
    if not phase or phase == "-":
        return

    # Increment cycle_day directly from last record (+1)
    last_cycle = last_info.get("cycle_day", "")
    try:
        cycle_day = str(int(last_cycle) + 1)
    except (ValueError, TypeError):
        cycle_day = ""

    if ym not in data:
        data[ym] = {}

    phase_day = compute_phase_day(phase)

    data[ym][day_int] = {
        "note": "-", "phase": phase,
        "phase_day": phase_day, "cycle_day": cycle_day,
    }

    write_period_tracker(data)
    print(f"  🌸 period_tracker.md: {date_str} → {phase} (自动延续)")


def update_period_tracker(date_str, text):
    data = read_period_data()
    year, month, day = date_str.split("-")
    ym = f"{year}-{month}"
    day_int = int(day)

    if ym not in data:
        data[ym] = {}
    if day_int in data[ym]:
        return

    # Normalize Chinese numerals to Arabic before pattern matching
    cn_num_map = {'一': '1', '二': '2', '三': '3', '四': '4', '五': '5',
                  '六': '6', '七': '7', '八': '8', '九': '9', '十': '10'}
    norm_text = text
    for cn, ar in cn_num_map.items():
        norm_text = norm_text.replace(f'第{cn}天', f'第{ar}天')

    # Extract phase from message: prefer "今天是X期" declaration over earlier mentions
    phase = None
    today_m = re.search(r'今天[是为]?\s*(月经期|卵泡期|排卵期|黄体期)', norm_text)
    if today_m:
        phase = today_m.group(1)
        day_m = re.search(r'第(\d+)天', norm_text)
        if day_m:
            phase = f"{phase}第{day_m.group(1)}天"
    if not phase:
        for pattern, label in [
            (r'月经期?第?(\d+)天', lambda m: f"月经期第{m.group(1)}天"),
            (r'卵泡期第?(\d+)天', lambda m: f"卵泡期第{m.group(1)}天"),
            (r'排卵期第?(\d+)天', lambda m: f"排卵期第{m.group(1)}天"),
            (r'黄体期第?(\d+)天', lambda m: f"黄体期第{m.group(1)}天"),
            (r'月经期', "月经期"),
            (r'卵泡期', "卵泡期"),
            (r'排卵期', "排卵期"),
            (r'黄体期', "黄体期"),
        ]:
            m = re.search(pattern, norm_text)
            if m:
                phase = label(m) if callable(label) else label
                day_m = re.search(r'第(\d+)天', norm_text)
                if day_m and '第' not in phase:
                    phase = f"{phase}第{day_m.group(1)}天"
                break
    if not phase:
        phase = estimate_period_phase(date_str, data) or "-"

    note = re.sub(r'(生理期|经期|大姨妈|例假|月经|period|来)[：:，,]?\s*',
                  '', text, flags=re.IGNORECASE).strip()[:50]
    note = note if note else "-"

    phase_day = compute_phase_day(phase) or compute_phase_day(norm_text)
    cycle_day = compute_cycle_day(date_str, data)
    if not cycle_day:
        last = find_last_period_record(data, ym, day_int)
        if last:
            _, _, _last_info = last
            try:
                cycle_day = str(int(_last_info.get("cycle_day", "")) + 1)
            except (ValueError, TypeError):
                pass

    data[ym][day_int] = {
        "note": note, "phase": phase,
        "phase_day": phase_day, "cycle_day": cycle_day,
    }

    write_period_tracker(data)
    print(f"  🌸 period_tracker.md: {date_str} → {phase}")

    # Add period tracker link to daily note
    filepath = daily_file(date_str)
    if os.path.exists(filepath):
        insert_after_section_header(filepath, "## 生理期记录",
                                    f"[[02_Journal/period_tracker#{date_str[:7]}|生理期追踪]]")


# ── Exercise tracker ──────────────────────────────────────────────────────────

def extract_exercise_duration(text):
    """Extract duration from exercise text. Returns (duration, content)."""
    m = re.search(r'(\d+\.?\d*)\s*(分钟|小时|hour|min|h\b)', text, re.IGNORECASE)
    if m:
        duration = f"{m.group(1)}{m.group(2)}"
        content = re.sub(r'\s*[的了做]?\s*' + re.escape(m.group(0)), '', text, count=1).strip()
        content = re.sub(r'^[的了做]\s*', '', content)
        return duration, content or text.replace(m.group(0), '').strip()
    return "-", text


def read_exercise_data():
    """Read exercise data from tracker table. Returns {YM: {day: {"duration": str, "content": str}}}."""
    tracker_path = os.path.join(JOURNAL_DIR, "exercise_tracker.md")
    if not os.path.exists(tracker_path):
        return {}
    content = open(tracker_path).read()
    data = {}
    for m in re.finditer(
        rf'\|\s*{_DATE_CELL}\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|',
        content
    ):
        date_str = m.group(1)
        ym = date_str[:7]
        day = int(date_str[8:])
        duration = m.group(2).strip()
        exercise_content = m.group(3).strip()
        if exercise_content and exercise_content != '-':
            data.setdefault(ym, {})[day] = {"duration": duration, "content": exercise_content}
    return data


def write_exercise_tracker(data):
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    tracker_path = os.path.join(JOURNAL_DIR, "exercise_tracker.md")

    parts = ["---\ntype: tracker\n---\n"]
    for ym in sorted(data.keys(), reverse=True):
        year, month = int(ym[:4]), int(ym[5:7])
        parts.append(f"\n## {ym}\n")

        # Calendar grid
        cal = calendar.monthcalendar(year, month)
        exercised = data[ym]
        parts.append("| 一 | 二 | 三 | 四 | 五 | 六 | 日 |")
        parts.append("| --- | --- | --- | --- | --- | --- | --- |")
        for week in cal:
            cells = []
            for day in week:
                if day == 0:
                    cells.append("  ")
                elif day in exercised:
                    cells.append(f" {day} ✅ ")
                else:
                    cells.append(f" {day} ⬜ ")
            parts.append("|" + "|".join(cells) + "|")

        # Record table
        parts.append(f"\n### 记录\n")
        parts.append("| 日期 | 时长 | 运动内容 |")
        parts.append("| --- | --- | --- |")
        for day in sorted(data[ym].keys(), reverse=True):
            d = f"{ym}-{day:02d}"
            entry = data[ym][day]
            duration = entry.get("duration", "-") if isinstance(entry, dict) else "-"
            exercise_content = entry.get("content", entry) if isinstance(entry, dict) else entry
            parts.append(f"| {_daily_link(d)} | {duration} | {exercise_content} |")

    open(tracker_path, "w").write("\n".join(parts) + "\n")


def update_exercise_tracker(date_str, exercise_entries):
    """Add exercise data to the tracker calendar."""
    data = read_exercise_data()
    year, month, day = date_str.split("-")
    ym = f"{year}-{month}"
    day_int = int(day)

    if ym not in data:
        data[ym] = {}

    # Extract duration and content, merge multiple entries
    durations = []
    contents = []
    existing = data[ym].get(day_int)
    if isinstance(existing, dict):
        if existing.get("duration", "-") != "-":
            durations.extend(d for d in existing["duration"].split("+") if d and d != "-")
        contents.extend(c.strip() for c in existing["content"].split(";") if c.strip())

    for entry in exercise_entries:
        duration, content = extract_exercise_duration(entry)
        if duration != "-":
            durations.append(duration)
        contents.append(content)

    def _dedupe_keep_order(items):
        seen = set()
        result = []
        for item in items:
            key = item.strip()
            if not key or key in seen:
                continue
            seen.add(key)
            result.append(key)
        return result

    durations = _dedupe_keep_order(durations)
    contents = _dedupe_keep_order(contents)

    data[ym][day_int] = {
        "duration": "+".join(durations) if durations else "-",
        "content": "; ".join(contents),
    }

    write_exercise_tracker(data)
    print(f"  🏃 exercise_tracker.md: {date_str} → {data[ym][day_int]}")

    # Add tracker link to fleeting note
    filepath = daily_file(date_str)
    if os.path.exists(filepath):
        insert_after_section_header(filepath, "## 运动记录",
                                    f"[[02_Journal/exercise_tracker#{date_str[:7]}|运动打卡日历]]")


# ── Daily note ────────────────────────────────────────────────────────────────

def update_daily_note(date_str, categories_found):
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    daily_path = journal_file(date_str)

    has_fleeting = any(c in categories_found for c in ("闪念", "饮食", "运动"))
    link = f"- {daily_wikilink(date_str, '闪念')}" if has_fleeting else ""

    if not os.path.exists(daily_path):
        with open(daily_path, "w") as f:
            f.write(
                f"\n## 📥 今日收集\n\n\n"
                f"## 💡 今日闪念\n{link}\n\n\n"
                f"## 📝 今日思考\n\n"
            )
    else:
        content = open(daily_path).read()
        if has_fleeting and link and link not in content:
            content = content.replace(
                "\n\n\n## 📝 今日思考",
                f"\n{link}\n\n\n## 📝 今日思考"
            )
        open(daily_path, "w").write(content)


def update_fleeting_summary(date_str, fleeting_entries):
    return


def add_diet_table(date_str):
    """Build and insert diet summary table into the fleeting note."""
    diet_entries = read_today_section(date_str, "饮食")
    if not diet_entries:
        return
    table = ai_build_diet_table(diet_entries)
    filepath = daily_file(date_str)
    if os.path.exists(filepath):
        insert_after_section_header(filepath, "## 饮食记录", table)


# ── Main ──────────────────────────────────────────────────────────────────────

# ── Main ──────────────────────────────────────────────────────────────────────

def process_messages(by_date, cats_by_date, weight_by_date, period_by_date,
                     exercise_by_date):
    """Core processing logic, shared by live and test mode."""
    total = 0
    for date_str in sorted(by_date.keys()):
        messages = by_date[date_str]
        sections_data = {k: [] for k in SECTION_ORDER}
        # 1. Collect all entries by section
        diet_with_times = []
        for time_str, category, text in messages:
            section_key = SECTION_MAP.get(category, "## 闪念").replace("## ", "")
            sections_data.setdefault(section_key, []).append(f"**{time_str}**　{text}")
            if category == "饮食":
                diet_with_times.append((time_str, text))
            total += 1

        # 2. Write initial note
        rebuild_fleeting(date_str, sections_data)

        # 3. Process weights
        for wt, w in weight_by_date.get(date_str, []):
            update_weight_tracker(date_str, w, wt)

        # 4. Process period
        if date_str in period_by_date:
            update_period_tracker(date_str, period_by_date[date_str])
        else:
            auto_extend_period_tracker(date_str)

        # 4.5 Process exercise
        if date_str in exercise_by_date:
            update_exercise_tracker(date_str, exercise_by_date[date_str])

        # 5. Re-read sections after weight/period inserts
        filepath = daily_file(date_str)
        if os.path.exists(filepath):
            content = open(filepath).read()
            new_sections = {k: [] for k in SECTION_ORDER}
            for section_name in SECTION_ORDER:
                new_sections[section_name] = _section_persisted_lines(section_name, content)
            sections_data = new_sections

        # 6. Add diet table
        if diet_with_times:
            table = ai_build_diet_table(diet_with_times)
            sections_data.setdefault("饮食记录", []).insert(0, table)

        # 7. Final rebuild
        rebuild_fleeting(date_str, sections_data)

        update_daily_note(date_str, cats_by_date.get(date_str, set()))

    return total


def main():
    import sys
    test_mode = "--test" in sys.argv

    if test_mode:
        # Load from cached test data
        test_file = os.path.join(os.path.dirname(__file__), "test_data.json")
        raw = json.load(open(test_file))
        date_str = datetime.now().strftime("%Y-%m-%d")
        by_date = {date_str: [(m["time"], m["category"], m["text"]) for m in raw]}
        cats_by_date = {date_str: set(m["category"] for m in raw)}
        weight_by_date = {}
        period_by_date = {}
        exercise_by_date = {}
        for m in raw:
            if m["category"] == "体重":
                wt = detect_weight_type(m["text"], m.get("time"))
                w = extract_weight(m["text"])
                if w:
                    weight_by_date.setdefault(date_str, []).append((wt, w))
            if m["category"] == "生理期":
                period_by_date[date_str] = m["text"]
            if m["category"] == "运动":
                exercise_by_date.setdefault(date_str, []).append(m["text"])
    else:
        # Live mode from Telegram Bot API
        total_updates, by_date, cats_by_date, weight_by_date, period_by_date, exercise_by_date = collect_live_updates()
        if total_updates == 0:
            print("No new messages.")
            return

    total = process_messages(by_date, cats_by_date, weight_by_date,
                            period_by_date, exercise_by_date)
    print(f"\nDone. {total} message(s) processed.")


if __name__ == "__main__":
    main()
