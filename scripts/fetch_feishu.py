#!/usr/bin/env python3
"""
Fetch messages from Feishu group → detect source → save to MindForge.
"""

import json
import os
import re
import subprocess
import sys
import urllib.request
import urllib.parse
from datetime import datetime
from html.parser import HTMLParser  # used by _MetaExtractor

# ── Load env vars from .env ────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))
from utils import load_env, get_vault_path
from codex_ai import analyze_source_material, generate_tags
from tag_index import append_note_to_tag_index
load_env()

# ── Config ────────────────────────────────────────────────────────────────────
APP_ID      = os.environ["FEISHU_APP_ID"]
APP_SECRET  = os.environ["FEISHU_APP_SECRET"]
CHAT_ID     = os.environ["FEISHU_CHAT_ID"]
VAULT       = get_vault_path()
OFFSET_FILE = os.path.join(VAULT, "scripts/.feishu_last_time")
# ─────────────────────────────────────────────────────────────────────────────

SOURCE_RULES = [
    ("小红书",   [r"xhslink\.com", r"xiaohongshu\.com", r"xhs\.cn"]),
    ("YouTube",  [r"youtube\.com", r"youtu\.be"]),
    ("X",        [r"twitter\.com", r"x\.com"]),
    ("微信公众号", [r"mp\.weixin\.qq\.com"]),
    ("抖音",     [r"douyin\.com", r"v\.douyin\.com", r"iesdouyin\.com"]),
]


# ── URL content fetching ──────────────────────────────────────────────────────

class _MetaExtractor(HTMLParser):
    """Extract og:title, og:description, and <title> from HTML."""
    def __init__(self):
        super().__init__()
        self.og_title = ""
        self.og_description = ""
        self.title = ""
        self._in_title = False
        self._done = False

    def handle_starttag(self, tag, attrs):
        if self._done:
            return
        attrs = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            prop = attrs.get("property", attrs.get("name", ""))
            content = attrs.get("content", "")
            if prop == "og:title" and not self.og_title:
                self.og_title = content.strip()
            elif prop == "og:description" and not self.og_description:
                self.og_description = content.strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "head":
            self._done = True

    def handle_data(self, data):
        if self._in_title and not self.title:
            self.title = data.strip()



def _open_url(url, timeout=12):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    })
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_url_metadata(url):
    """Return (page_title, og_description) from URL. Empty strings on failure."""
    try:
        with _open_url(url) as r:
            # Only read first 64 KB for metadata
            raw = r.read(65536).decode("utf-8", errors="replace")
        parser = _MetaExtractor()
        parser.feed(raw)
        title = parser.og_title or parser.title
        # Strip site suffix (e.g. " - 知乎" or " | 微信公众平台")
        title = re.sub(r"\s*[-|–—]\s*[^-|–—]{2,20}$", "", title).strip()
        return title, parser.og_description
    except Exception as e:
        print(f"  URL metadata fetch failed: {e}")
        return "", ""


def fetch_web_content(url):
    """Fetch article text via Jina Reader (r.jina.ai). Returns full content or empty."""
    jina_url = "https://r.jina.ai/" + url
    try:
        req = urllib.request.Request(jina_url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; MindForge/1.0)",
            "Accept": "text/plain",
        })
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"  Jina Reader fetch failed: {e}")
        return ""


# Nitter instances to try for Twitter/X content
_NITTER_INSTANCES = [
    "nitter.privacydev.net",
    "nitter.poast.org",
    "nitter.cz",
]


def fetch_twitter_content(url):
    """Try fetching tweet content via Jina Reader, then nitter instances."""
    # 1. Try Jina Reader first (handles JS rendering)
    content = fetch_web_content(url)
    if content and len(content) > 100:
        return content

    # 2. Fall back to nitter mirrors
    # Convert twitter.com/x.com URL to nitter URL
    path = re.sub(r"https?://(www\.)?(twitter\.com|x\.com)", "", url)
    for instance in _NITTER_INSTANCES:
        nitter_url = f"https://{instance}{path}"
        try:
            with _open_url(nitter_url, timeout=10) as r:
                raw = r.read(100000).decode("utf-8", errors="replace")
            # Extract tweet text from nitter HTML
            match = re.search(
                r'class="tweet-content[^"]*"[^>]*>(.*?)</div>',
                raw, re.DOTALL
            )
            if match:
                text = re.sub(r"<[^>]+>", "", match.group(1)).strip()
                if text:
                    print(f"  Tweet content via {instance}")
                    return text
        except Exception:
            continue

    return ""


def fetch_youtube_transcript(url):
    """Use yt-dlp to get video title and auto-subtitles.
    Returns (title: str, transcript: str). Either may be empty."""
    import glob
    try:
        result = subprocess.run(
            ["yt-dlp", "--skip-download",
             "--write-auto-sub", "--sub-langs", "zh-Hans,zh,en",
             "--sub-format", "vtt", "--cookies-from-browser", "chrome",
             "--print", "title",
             "-o", "/tmp/mindforge_yt_%(id)s", url],
            capture_output=True, text=True, timeout=60
        )
        # --print title outputs the title as the first stdout line
        yt_title = result.stdout.split("\n")[0].strip()

        vtt_files = glob.glob("/tmp/mindforge_yt_*.vtt")
        if not vtt_files:
            if "no subtitles" in result.stderr.lower() or "no automatic captions" in result.stderr.lower():
                print("  No subtitles available for this video")
            return yt_title, ""

        vtt = open(vtt_files[0]).read()
        for f in vtt_files:
            os.remove(f)
        lines, seen = [], set()
        for line in vtt.splitlines():
            if re.match(r"^\d{2}:\d{2}:\d{2}", line) or re.match(r"^WEBVTT", line):
                continue
            line = re.sub(r"<[^>]+>", "", line).strip()
            if line and line not in seen:
                seen.add(line)
                lines.append(line)
        return yt_title, " ".join(lines)
    except FileNotFoundError:
        print("  yt-dlp not found")
    except Exception as e:
        print(f"  YouTube transcript failed: {e}")
    return "", ""


def sanitize_title(title):
    """Convert special characters to readable equivalents for use as filename."""
    replacements = [
        ("&", "and"), ("+", "plus"), ("|", "-"), ("｜", "-"),
        (":", "-"), ("：", "-"), ("/", "-"), ("／", "-"), ("\\", "-"),
        ("—", "-"), ("–", "-"), (" - ", " "),
    ]
    for src, dst in replacements:
        title = title.replace(src, dst)
    # Remove remaining non-filename chars (keep word chars, Chinese, spaces, dashes)
    title = re.sub(r"[^\w\u4e00-\u9fff\s\-]", "", title)
    # Collapse multiple spaces or dashes
    title = re.sub(r"[\s\-]+", " ", title).strip()
    return title


def ai_analyze(text, source="", source_type="", page_title="", page_content="", first_url=""):
    """Return (title, tags, summary) via the local Codex backend."""
    try:
        title, tags, summary = analyze_source_material(
            source=source,
            source_type=source_type,
            text=text,
            page_title=page_title,
            page_content=page_content,
            url=first_url,
        )
        title = sanitize_title(title or page_title)
        return title, tags, summary
    except Exception as e:
        print(f"  AI analyze failed: {e}")
        title = sanitize_title(page_title) if page_title else re.split(r"\s+", re.sub(r"http\S+", "", text).strip())[0][:20]
        return title, ["待整理"], ""


# ── Journal ───────────────────────────────────────────────────────────────────

def update_daily_note(date_str, note_stem, title, source):
    journal_dir = os.path.join(VAULT, "02_Journal", date_str[:7])
    os.makedirs(journal_dir, exist_ok=True)
    daily_path = os.path.join(journal_dir, f"{date_str}.md")

    item = f"- [[00_Source Materials/{source}/{note_stem}|{title}]]"

    if not os.path.exists(daily_path):
        with open(daily_path, "w") as f:
            f.write(
                f"\n## 📥 今日收集\n{item}\n\n\n"
                f"## 💡 今日闪念\n\n\n"
                f"## 📝 今日思考\n\n"
            )
    else:
        content = open(daily_path).read()
        if item not in content:
            content = content.replace(
                "\n\n\n## 💡 今日闪念",
                f"\n{item}\n\n\n## 💡 今日闪念"
            )
            open(daily_path, "w").write(content)


def link_fleeting_to_daily(date_str):
    journal_path = os.path.join(VAULT, "02_Journal", date_str[:7], f"{date_str}.md")
    daily_record_path = os.path.join(VAULT, "01_Daily", date_str[:7], f"{date_str}.md")

    if not os.path.exists(daily_record_path) or not os.path.exists(journal_path):
        return

    content = open(journal_path).read()
    link = f"- [[01_Daily/{date_str[:7]}/{date_str}|{date_str} 今日记录]]"
    if link not in content:
        content = content.replace(
            "## 💡 今日闪念\n",
            f"## 💡 今日闪念\n{link}\n"
        )
        open(journal_path, "w").write(content)


# ── Feishu helpers ────────────────────────────────────────────────────────────

def feishu_request(method, url, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def get_token():
    res = feishu_request("POST",
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        {"app_id": APP_ID, "app_secret": APP_SECRET})
    return res["tenant_access_token"]


def load_last_time():
    if os.path.exists(OFFSET_FILE):
        return open(OFFSET_FILE).read().strip()
    return str(int(datetime.now().timestamp()) - 7 * 86400)


def save_last_time(ts):
    os.makedirs(os.path.dirname(OFFSET_FILE), exist_ok=True)
    open(OFFSET_FILE, "w").write(str(ts))


def extract_text(msg):
    body = msg.get("body", {})
    content_str = body.get("content", "")
    try:
        content = json.loads(content_str)
        if isinstance(content, list):
            parts = []
            for line in content:
                for el in line:
                    if el.get("tag") == "text":
                        parts.append(el.get("text", ""))
                    elif el.get("tag") == "a":
                        parts.append(el.get("href", ""))
            return "\n".join(parts).strip()
        if isinstance(content, dict) and "text" in content:
            return content["text"].strip()
    except Exception:
        pass
    try:
        obj = json.loads(content_str)
        if isinstance(obj, dict) and "text" in obj:
            return obj["text"].strip()
    except Exception:
        pass
    return content_str.strip()


def clean_body(text):
    body = re.sub(r"http\S+", "", text)
    body = re.sub(r"(复制打开抖音.*|复制内容后.*|打开【.*?】.*|【.*?】里有.*|快去围观.*|直接查看.*)", "", body)
    body = re.sub(r"\d+\.\d+\s*复制.*", "", body)
    body = re.sub(r"[A-Za-z0-9]{6,}:/\s*\d+/\d+\s*\S+", "", body)
    return re.sub(r"\n{3,}", "\n\n", body).strip()


def clean_fetched_content(text):
    """Strip Jina/nitter metadata header and image links from fetched content."""
    # Remove Jina Reader header lines (Title:, URL Source:, Published Time:, Markdown Content:)
    text = re.sub(r"^(Title|URL Source|Published Time|Markdown Content):.*\n?", "", text, flags=re.MULTILINE)
    # Remove linked images: [![alt](img)](link) — must come before bare image removal
    text = re.sub(r"\[!\[.*?\]\(.*?\)\]\(.*?\)", "", text)
    # Remove bare images: ![alt](url)
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    # Remove empty links left over: [](url)
    text = re.sub(r"\[\]\(.*?\)", "", text)
    # Collapse leftover blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def detect_source(text):
    for source, patterns in SOURCE_RULES:
        for p in patterns:
            if re.search(p, text, re.IGNORECASE):
                return source
    return "Web"


def source_type_for(source):
    mapping = {
        "Web": "article",
        "微信公众号": "article",
        "YouTube": "short-video",
        "X": "social-post",
        "小红书": "image-post",
        "抖音": "short-video",
        "飞书": "note",
    }
    return mapping.get(source, "article")


def capture_method_for(source, has_url, page_content):
    if source == "YouTube":
        return "yt-dlp"
    if source in ("Web", "微信公众号") and has_url:
        return "jina"
    if source == "飞书":
        return "api"
    if source in ("小红书", "抖音"):
        return "manual"
    if source == "X":
        return "jina" if page_content else "manual"
    return "manual"


def capture_status_for(source, page_content, body):
    if source in ("小红书", "抖音"):
        return "partial"
    if source == "飞书":
        return "full"
    if page_content:
        return "full"
    if body:
        return "partial"
    return "metadata_only"


def build_source_id(msg):
    return f"feishu:{msg['message_id']}"


def load_existing_source_ids():
    source_root = os.path.join(VAULT, "00_Source Materials")
    existing_ids = set()
    if not os.path.exists(source_root):
        return existing_ids

    for root, _dirs, files in os.walk(source_root):
        for filename in files:
            if not filename.endswith(".md"):
                continue
            path = os.path.join(root, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for _ in range(20):
                        line = f.readline()
                        if not line:
                            break
                        if line.startswith("source_id:"):
                            value = line.split(":", 1)[1].strip()
                            if (
                                len(value) >= 2
                                and value[0] == value[-1]
                                and value[0] in {'"', "'"}
                            ):
                                value = value[1:-1]
                            existing_ids.add(value)
                            break
            except Exception:
                continue
    return existing_ids


# ── Save note ─────────────────────────────────────────────────────────────────

_JUNK_PATTERNS = [
    r"This message was recalled",   # Feishu recall notification
    r"消息已撤回",
    r"^application/json",           # raw HTTP response leaked into message
]
_INTERNAL_URL_RE = re.compile(r"https?://open\.feishu\.cn")


def _is_junk(text, urls):
    """Return True if this message should be silently skipped."""
    for pat in _JUNK_PATTERNS:
        if re.search(pat, text, re.IGNORECASE):
            return True
    # Only URL is an internal Feishu endpoint (e.g. webhook test echo)
    if urls and all(_INTERNAL_URL_RE.match(u) for u in urls) and not re.search(r"[\u4e00-\u9fff]{5,}", text):
        return True
    return False


def save_note(msg, seen_source_ids):
    ts       = int(msg["create_time"]) // 1000
    date_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    time_str = datetime.fromtimestamp(ts).strftime("%H:%M")
    text     = extract_text(msg)
    if not text.strip():
        return

    source_id = build_source_id(msg)
    if source_id in seen_source_ids:
        print(f"  [skip] duplicate message: {source_id}")
        return

    urls = re.findall(r"https?://\S+", text)
    if _is_junk(text, urls):
        print(f"  [skip] junk message: {text[:40]!r}")
        return

    source = detect_source(text) if urls else "飞书"
    folder = os.path.join(VAULT, "00_Source Materials", source)
    os.makedirs(folder, exist_ok=True)

    first_url = urls[0] if urls else ""

    # ── Fetch rich content from URL ────────────────────────────────────────
    page_title, og_desc = "", ""
    page_content        = ""

    if first_url:
        print(f"  Fetching metadata: {first_url[:60]}…")
        page_title, og_desc = fetch_url_metadata(first_url)

        if source == "Web":
            print(f"  Fetching article body (Jina Reader)…")
            page_content = fetch_web_content(first_url)
        elif source == "YouTube":
            print(f"  Fetching YouTube transcript…")
            yt_title, page_content = fetch_youtube_transcript(first_url)
            if yt_title:
                page_title = yt_title  # yt-dlp title is more reliable than og:title
        elif source == "X":
            print(f"  Fetching tweet content…")
            page_content = fetch_twitter_content(first_url)
        # 小红书/抖音: no reliable fetch, use share text as-is

    body = clean_fetched_content(page_content) if page_content else clean_body(text)
    source_type = source_type_for(source)

    # No content available — keep the page title, but still generate usable tags.
    if not page_content and source in ("微信公众号", "YouTube"):
        title = sanitize_title(page_title) if page_title else msg.get("message_id", "")
        tags = generate_tags(
            title=title,
            source=source,
            source_type=source_type,
            body=body or og_desc or text,
            summary=og_desc,
            url=first_url,
        )
        summary = og_desc or ""
    else:
        title, tags, summary = ai_analyze(
            text,
            source=source,
            source_type=source_type,
            page_title=page_title,
            page_content=page_content,
            first_url=first_url,
        )

    title = title or msg["message_id"]
    tags = tags or ["待整理"]
    capture_method = capture_method_for(source, bool(first_url), bool(page_content))
    capture_status = capture_status_for(source, bool(page_content), body)

    filename = f"{title}.md"
    filepath = os.path.join(folder, filename)

    if os.path.exists(filepath):
        filename = f"{title}_{date_str}_{time_str.replace(':', '')}.md"
        filepath = os.path.join(folder, filename)
        if os.path.exists(filepath):
            return

    url_line  = f"url: {first_url}" if first_url else "url: "
    tags_yaml = "\n".join(f"  - {t}" for t in tags)
    note_stem = filename[:-3]

    content = f"""---
source: {source}
source_type: {source_type}
capture_method: {capture_method}
capture_status: {capture_status}
source_id: {source_id}
title: {title}
date: "[[02_Journal/{date_str[:7]}/{date_str}|{date_str}]]"
time: {time_str}
{url_line}
tags:
{tags_yaml}
---

{body}

---

## 摘要

{summary}

## 我的想法

"""
    with open(filepath, "w") as f:
        f.write(content)
    print(f"  [{source}] {filename}  tags: {', '.join(tags)}")

    update_daily_note(date_str, note_stem, title, source)
    append_note_to_tag_index(f"00_Source Materials/{source}/{note_stem}", title, date_str, tags)
    link_fleeting_to_daily(date_str)
    seen_source_ids.add(source_id)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    token     = get_token()
    last_time = load_last_time()
    seen_source_ids = load_existing_source_ids()
    new_notes = 0
    processed_pages = 0
    page_token = None

    while True:
        url = (f"https://open.feishu.cn/open-apis/im/v1/messages"
               f"?container_id_type=chat&container_id={CHAT_ID}"
               f"&start_time={last_time}&page_size=50&sort_type=ByCreateTimeAsc")
        if page_token:
            url += f"&page_token={urllib.parse.quote(page_token)}"

        res = feishu_request("GET", url, token=token)
        data = res.get("data", {})
        messages = data.get("items", [])
        has_more = data.get("has_more", False)
        page_token = data.get("page_token")

        if not messages and processed_pages == 0:
            print("No new messages.")
            return
        if not messages:
            break

        page_latest_ts = int(last_time)
        for msg in messages:
            ts = int(msg["create_time"]) // 1000
            if ts > page_latest_ts:
                page_latest_ts = ts
            if msg.get("sender", {}).get("sender_type", "") == "system":
                continue
            if msg.get("msg_type") == "system":
                continue
            before = len(seen_source_ids)
            save_note(msg, seen_source_ids)
            if len(seen_source_ids) > before:
                new_notes += 1

        save_last_time(page_latest_ts)
        processed_pages += 1

        if not has_more or not page_token:
            break

    print(f"\nDone. {new_notes} new note(s) saved to MindForge across {processed_pages} page(s).")


if __name__ == "__main__":
    main()
