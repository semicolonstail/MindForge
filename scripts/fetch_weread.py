#!/usr/bin/env python3
"""
Fetch WeChat Reading (微信读书) highlights & notes grouped by date
→ save as daily source notes in 00_Source Materials/微信读书/

Required .env vars:
  WR_SKEY   — session key from weread.qq.com cookie (wr_skey)
  WR_VID    — user VID from weread.qq.com cookie (wr_vid)  [optional]

To get these:
  1. Open weread.qq.com in browser and log in
  2. Open DevTools → Application → Cookies → weread.qq.com
  3. Copy values of wr_skey (and optionally wr_vid)
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from utils import load_env, get_vault_path
from codex_ai import generate_tags
from tag_index import append_note_to_tag_index

load_env()

WR_SKEY = os.environ.get("WR_SKEY", "")
WR_VID  = os.environ.get("WR_VID", "")
WR_COOKIE_HEADER = ""
VAULT   = get_vault_path()

BASE    = "https://weread.qq.com"
DEFAULT_RECENT_LIMIT = 3
DATA_DIR = os.path.join(os.path.dirname(__file__), "data", "weread")
STATE_FILE = os.path.join(DATA_DIR, "state.json")


class WereadAuthError(RuntimeError):
    """Raised when WeRead credentials are likely invalid or expired."""
    pass


def load_state():
    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                state = json.load(f)
        except Exception:
            state = {}
    else:
        state = {}

    sync = state.setdefault("sync", {})
    sync.setdefault("last_item_create_time", None)
    sync.setdefault("last_sync_at", None)
    sync.setdefault("last_mode", None)
    sync.setdefault("last_scanned_book_count", 0)
    sync.setdefault("last_new_item_count", 0)
    return state


def save_state(state):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def set_credentials(wr_skey, wr_vid="", cookie_header=""):
    global WR_SKEY, WR_VID, WR_COOKIE_HEADER
    WR_SKEY = (wr_skey or "").strip()
    WR_VID = (wr_vid or "").strip()
    WR_COOKIE_HEADER = (cookie_header or "").strip()


def _cookie_value(cookie_jar, name):
    for cookie in cookie_jar:
        if cookie.name == name and "weread.qq.com" in cookie.domain:
            return cookie.value
    return ""


def _cookie_header_from_jar(cookie_jar):
    parts = []
    for cookie in cookie_jar:
        if "weread.qq.com" not in cookie.domain:
            continue
        if not cookie.value:
            continue
        parts.append(f"{cookie.name}={urllib.parse.quote(cookie.value)}")
    return "; ".join(parts)


def get_browser_cookie_candidates():
    try:
        import browser_cookie3
    except Exception:
        return [], []

    candidates = []
    issues = []
    loaders = [
        ("Safari", getattr(browser_cookie3, "safari", None)),
        ("Chrome", getattr(browser_cookie3, "chrome", None)),
        ("Edge", getattr(browser_cookie3, "edge", None)),
        ("Brave", getattr(browser_cookie3, "brave", None)),
        ("Chromium", getattr(browser_cookie3, "chromium", None)),
        ("Firefox", getattr(browser_cookie3, "firefox", None)),
    ]

    for browser_name, loader in loaders:
        if loader is None:
            continue
        try:
            jar = loader(domain_name="weread.qq.com")
        except PermissionError:
            issues.append({
                "browser": browser_name,
                "reason": "permission_denied",
            })
            continue
        except Exception:
            continue

        wr_skey = _cookie_value(jar, "wr_skey")
        wr_vid = _cookie_value(jar, "wr_vid")
        cookie_header = _cookie_header_from_jar(jar)
        if wr_skey:
            candidates.append({
                "source": "browser",
                "browser": browser_name,
                "wr_skey": wr_skey,
                "wr_vid": wr_vid,
                "cookie_header": cookie_header,
            })

    return candidates, issues


def get_credential_candidates():
    candidates = []
    issues = []
    seen = set()

    browser_candidates, browser_issues = get_browser_cookie_candidates()
    issues.extend(browser_issues)

    for candidate in browser_candidates:
        key = (candidate["wr_skey"], candidate.get("wr_vid", ""))
        if key not in seen:
            candidates.append(candidate)
            seen.add(key)

    if WR_SKEY:
        key = (WR_SKEY, WR_VID)
        if key not in seen:
            candidates.append({
                "source": "env",
                "browser": "",
                "wr_skey": WR_SKEY,
                "wr_vid": WR_VID,
                "cookie_header": "",
            })

    return candidates, issues


# ── HTTP client ───────────────────────────────────────────────────────────────

def wr_get(path, params=None, referer="https://weread.qq.com/", extra_headers=None):
    cookie = WR_COOKIE_HEADER
    if not cookie:
        cookie = f"wr_skey={WR_SKEY}"
        if WR_VID:
            cookie += f"; wr_vid={WR_VID}"
    url = BASE + path
    if params:
        url += "?" + "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
    headers = {
        "Cookie": cookie,
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Referer": referer,
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read())

    if isinstance(data, dict) and data.get("errCode") not in (None, 0):
        err_code = data.get("errCode")
        err_msg = data.get("errMsg", "")
        if err_code == -2012 or "登录" in err_msg:
            raise WereadAuthError("WR_SKEY may have expired")
        raise RuntimeError(f"WeRead API error {err_code}: {err_msg}")

    return data

# ── WeRead API wrappers ────────────────────────────────────────────────────────

def get_bookshelf():
    """Return list of books on the shelf."""
    data = wr_get("/web/shelf/sync", {"synckey": 0, "teenmode": 0, "accessToken": "", "userVid": WR_VID or 0})
    return data.get("books", [])


def get_notebook_books():
    """Return books that actually have notebook/highlight data."""
    data = wr_get("/api/user/notebook")
    return data.get("books", [])


def get_highlights(book_id):
    """Return list of highlight objects for a book."""
    data = wr_get(
        "/web/book/bookmarklist",
        {"bookId": book_id},
        referer=f"https://weread.qq.com/web/reader/{book_id}",
    )
    return data


def get_notes(book_id):
    """Return list of review/note objects for a book."""
    data = wr_get("/web/review/list", {
        "bookId": book_id, "listType": 11, "mine": 1, "syncKey": 0
    })
    return data.get("reviews", [])


def parse_args():
    parser = argparse.ArgumentParser(
        description="Fetch WeRead highlights and notes into MindForge."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_RECENT_LIMIT,
        help="For first run/full rescan only: scan the most recent N books (default: 3).",
    )
    parser.add_argument(
        "--full-rescan",
        action="store_true",
        help="Ignore local incremental state and rescan all items from the selected books.",
    )
    return parser.parse_args()


def _book_metadata(book_entry):
    book = book_entry.get("book")
    if not isinstance(book, dict) or not book:
        book = book_entry
    return book


def _book_sort_key(book_entry):
    book = _book_metadata(book_entry)
    return int(
        book_entry.get("updateTime")
        or book.get("updateTime")
        or book_entry.get("sort")
        or book.get("sort")
        or 0
    )


def _notebook_sort_key(book_entry):
    direct_sort = book_entry.get("sort")
    if direct_sort:
        return int(direct_sort)

    read_info = book_entry.get("readInfo") or {}
    for key in ("readingBookDate", "finishedDate"):
        value = read_info.get(key)
        if value:
            return int(value)

    last_read_date = str(book_entry.get("lastReadDate") or "").strip()
    if last_read_date:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return int(datetime.strptime(last_read_date, fmt).timestamp())
            except ValueError:
                continue

    return int(book_entry.get("updateTime") or 0)


def pick_recent_books(books, limit):
    if limit <= 0:
        return books
    return sorted(books, key=_book_sort_key, reverse=True)[:limit]


def pick_recent_notebook_books(books, limit):
    if limit <= 0:
        return books
    return sorted(books, key=_notebook_sort_key, reverse=True)[:limit]


# ── Date grouping ─────────────────────────────────────────────────────────────

def ts_to_date(ts):
    """Unix timestamp → 'YYYY-MM-DD' (local time)."""
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def ts_to_datetime(ts):
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def iso_to_timestamp(value):
    value = str(value or "").strip()
    if not value:
        return 0
    try:
        return int(datetime.fromisoformat(value).timestamp())
    except ValueError:
        return 0


def pick_books_changed_since(books, threshold_ts, sort_key_fn):
    if not threshold_ts:
        return []
    selected = []
    for book in books:
        sort_key = sort_key_fn(book)
        if sort_key and sort_key >= threshold_ts:
            selected.append(book)
    return sorted(selected, key=sort_key_fn, reverse=True)


def _chapter_map(highlight_payload):
    chapter_lookup = {}
    for chapter in highlight_payload.get("chapters", []):
        chapter_uid = chapter.get("chapterUid")
        title = (chapter.get("title") or "").strip()
        if chapter_uid is not None and title:
            chapter_lookup[chapter_uid] = title
    return chapter_lookup


def collect_all(books, min_create_time=None):
    """
    Returns grouped items plus per-run stats.
    """
    grouped = defaultdict(list)
    stats = {
        "books": [],
        "fetched_highlights": 0,
        "fetched_notes": 0,
        "kept_highlights": 0,
        "kept_notes": 0,
        "newest_seen_create_time": min_create_time or 0,
    }

    for book_entry in books:
        # The bookshelf response may either nest metadata under "book"
        # or expose fields directly at the top level.
        book = _book_metadata(book_entry)
        book_id    = book.get("bookId", "")
        book_title = book.get("title", book_id)

        if not book_id:
            continue

        print(f"  Fetching: 《{book_title}》…")
        book_stats = {
            "title": book_title,
            "highlights": 0,
            "notes": 0,
            "kept_highlights": 0,
            "kept_notes": 0,
        }
        chapter_lookup = {}

        # Highlights
        try:
            highlight_payload = get_highlights(book_id)
            chapter_lookup = _chapter_map(highlight_payload)
            for h in highlight_payload.get("updated", []):
                book_stats["highlights"] += 1
                stats["fetched_highlights"] += 1
                ts      = h.get("createTime", 0)
                date    = ts_to_date(ts)
                chapter = (
                    h.get("chapterName", "")
                    or chapter_lookup.get(h.get("chapterUid"), "")
                )
                text    = h.get("markText", "").strip()
                if ts:
                    stats["newest_seen_create_time"] = max(stats["newest_seen_create_time"], ts)
                if min_create_time and ts and ts <= min_create_time:
                    continue
                if text:
                    book_stats["kept_highlights"] += 1
                    stats["kept_highlights"] += 1
                    grouped[date].append({
                        "book_id":    book_id,
                        "book_title": book_title,
                        "type":       "highlight",
                        "chapter":    chapter,
                        "range":      h.get("range", ""),
                        "text":       text,
                        "create_time": ts,
                    })
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise WereadAuthError("WR_SKEY may have expired") from e
            print(f"    Highlights failed ({book_title}): HTTP {e.code}")
        except Exception as e:
            print(f"    Highlights failed ({book_title}): {e}")

        # Notes / reviews
        try:
            for review in get_notes(book_id):
                book_stats["notes"] += 1
                stats["fetched_notes"] += 1
                r       = review.get("review", review)
                ts      = r.get("createTime", 0)
                date    = ts_to_date(ts)
                chapter = (
                    r.get("chapterName", "")
                    or chapter_lookup.get(r.get("chapterUid"), "")
                )
                text    = r.get("content", "").strip()
                if ts:
                    stats["newest_seen_create_time"] = max(stats["newest_seen_create_time"], ts)
                if min_create_time and ts and ts <= min_create_time:
                    continue
                if text:
                    book_stats["kept_notes"] += 1
                    stats["kept_notes"] += 1
                    grouped[date].append({
                        "book_id":    book_id,
                        "book_title": book_title,
                        "type":       "note",
                        "chapter":    chapter,
                        "range":      r.get("range", ""),
                        "text":       text,
                        "create_time": ts,
                    })
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise WereadAuthError("WR_SKEY may have expired") from e
            print(f"    Notes failed ({book_title}): HTTP {e.code}")
        except Exception as e:
            print(f"    Notes failed ({book_title}): {e}")

        print(
            "    -> highlights "
            f"{book_stats['kept_highlights']}/{book_stats['highlights']}, "
            "notes "
            f"{book_stats['kept_notes']}/{book_stats['notes']}"
        )
        stats["books"].append(book_stats)

    return grouped, stats


# ── Note writing ──────────────────────────────────────────────────────────────

def safe_title(s):
    return re.sub(r'[\\/:*?"<>|]', "", s).strip()


def note_relative_path(date_str, book_title):
    safe_book = safe_title(book_title)
    return f"00_Source Materials/微信读书/{safe_book}/{date_str}-{safe_book}"


def note_filepath(date_str, book_title):
    rel = note_relative_path(date_str, book_title)
    return os.path.join(VAULT, rel + ".md")


def preserve_manual_section(existing):
    marker = "\n## 我的想法"
    if marker in existing:
        return existing.split(marker, 1)[1]
    return "\n\n"


def format_note_content(date_str, book_title, entries, tags, existing=""):
    # Deduplicate exact duplicate entries while keeping stable order.
    deduped = []
    seen = set()
    for entry in sorted(entries, key=lambda x: (x["create_time"], x["type"], x["chapter"], x.get("range") or "", x["text"])):
        key = (
            entry["type"],
            entry["chapter"] or "",
            entry.get("range") or "",
            entry["text"],
            entry["create_time"],
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(entry)

    by_chapter = defaultdict(list)
    for entry in deduped:
        by_chapter[entry["chapter"] or "未分章"].append(entry)

    body_parts = []
    for chapter, chapter_entries in by_chapter.items():
        body_parts.append(f"\n### {chapter}\n")
        chapter_entries = sorted(
            chapter_entries,
            key=lambda x: (x["create_time"], x["type"], x.get("range") or "", x["text"]),
        )
        notes_by_range = defaultdict(list)
        for entry in chapter_entries:
            if entry["type"] != "note":
                continue
            note_range = entry.get("range") or ""
            if note_range:
                notes_by_range[note_range].append(entry)

        rendered_note_ids = set()
        blocks = []
        current_block = None

        for entry in chapter_entries:
            if entry["type"] == "highlight":
                current_block = [f"📌 {entry['text']}"]
                highlight_range = entry.get("range") or ""
                for note in notes_by_range.get(highlight_range, []):
                    rendered_note_ids.add(id(note))
                    current_block.append(f"💬 {note['text']}")
                blocks.append(current_block)
                continue

            if id(entry) in rendered_note_ids:
                continue

            note_line = f"💬 {entry['text']}"
            if current_block is not None:
                current_block.append(note_line)
            else:
                blocks.append([note_line])
                current_block = blocks[-1]

        if blocks:
            rendered_blocks = ["\n".join(block).rstrip() for block in blocks if block]
            body_parts.append("\n\n".join(rendered_blocks).rstrip() + "\n\n")
    body = "".join(body_parts).rstrip()

    time_str = datetime.fromtimestamp(deduped[0]["create_time"]).strftime("%H:%M")
    manual_section = preserve_manual_section(existing)

    return f"""---
source: 微信读书
source_type: reading-note
capture_method: api
capture_status: full
date: "[[02_Journal/{date_str[:7]}/{date_str}|{date_str}]]"
time: {time_str}
url: https://weread.qq.com/web/bookDetail/{deduped[0]['book_id']}
tags:
{chr(10).join(f"  - {tag}" for tag in tags)}
---

## 《{book_title}》
{body}



## 我的想法{manual_section}"""


def save_daily_notes(grouped):
    created = 0
    updated = 0
    for date_str, items in sorted(grouped.items()):
        # Group by book within this date
        by_book = defaultdict(list)
        for item in items:
            by_book[item["book_title"]].append(item)

        for book_title, entries in by_book.items():
            rel_path = note_relative_path(date_str, book_title)
            filepath = note_filepath(date_str, book_title)
            folder = os.path.dirname(filepath)
            fname = os.path.basename(filepath)
            os.makedirs(folder, exist_ok=True)

            if os.path.exists(filepath):
                existing = open(filepath, encoding="utf-8").read()
            else:
                existing = ""

            raw_note_body = "\n".join(
                f"{entry['chapter'] or '未分章'} {entry['text']}".strip()
                for entry in sorted(entries, key=lambda x: (x["create_time"], x["type"]))
            )
            tags = generate_tags(
                title=book_title,
                source="微信读书",
                source_type="reading-note",
                body=raw_note_body,
                url=f"https://weread.qq.com/web/bookDetail/{entries[0]['book_id']}",
            )
            content = format_note_content(date_str, book_title, entries, tags, existing)

            if not existing:
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                print(f"  [微信读书] {os.path.relpath(filepath, VAULT)}")
                created += 1

                update_daily_note(date_str, book_title, rel_path)
                append_note_to_tag_index(
                    rel_path,
                    book_title,
                    date_str,
                    tags,
                )
            else:
                if content != existing:
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write(content)
                    print(f"  [微信读书] updated {os.path.relpath(filepath, VAULT)}")
                    updated += 1

                update_daily_note(date_str, book_title, rel_path)
                append_note_to_tag_index(
                    rel_path,
                    book_title,
                    date_str,
                    tags,
                )

    return created, updated


def update_daily_note(date_str, title, relative_note_path):
    journal_dir = os.path.join(VAULT, "02_Journal", date_str[:7])
    os.makedirs(journal_dir, exist_ok=True)
    daily_path = os.path.join(journal_dir, f"{date_str}.md")
    item = f"- [[{relative_note_path}|《{title}》 {date_str}]]"

    if not os.path.exists(daily_path):
        with open(daily_path, "w", encoding="utf-8") as f:
            f.write(f"\n## 📥 今日收集\n{item}\n\n\n"
                    f"## 💡 今日闪念\n\n\n"
                    f"## 📝 今日思考\n\n")
    else:
        content = open(daily_path, encoding="utf-8").read()
        if item not in content:
            anchor = "\n\n\n## 💡 今日闪念"
            if anchor in content:
                content = content.replace(anchor, f"\n{item}{anchor}", 1)
            else:
                content = content.rstrip() + f"\n\n## 📥 今日收集\n{item}\n"
            open(daily_path, "w", encoding="utf-8").write(content)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    args = parse_args()
    state = load_state()
    print("── 微信读书同步 ──────────────────────────────")
    print("Fetching bookshelf…")
    credential_candidates, credential_issues = get_credential_candidates()
    if not credential_candidates:
        print("Error fetching bookshelf: no available WeRead credentials.")
        print("  → 先登录微信读书网页版，再运行同步。")
        print("  → 如果自动读取浏览器 cookie 失败，再从 DevTools -> Application -> Cookies 手动获取 wr_skey。")
        sys.exit(1)

    books = None
    auth_failures = []
    last_error = None
    used_candidate = None
    for candidate in credential_candidates:
        set_credentials(
            candidate["wr_skey"],
            candidate.get("wr_vid", ""),
            candidate.get("cookie_header", ""),
        )
        try:
            books = get_bookshelf()
            used_candidate = candidate
            break
        except WereadAuthError as e:
            auth_failures.append(candidate)
            last_error = e
            continue
        except urllib.error.HTTPError as e:
            last_error = e
            if e.code in (401, 403):
                auth_failures.append(candidate)
                continue
            print(f"Error fetching bookshelf: HTTP {e.code}")
            print("  → Check network access to weread.qq.com and try again.")
            sys.exit(1)
        except urllib.error.URLError as e:
            print(f"Error fetching bookshelf: {e}")
            print("  → Check network access to weread.qq.com and try again.")
            sys.exit(1)
        except Exception as e:
            last_error = e
            continue

    if books is None:
        permission_denied_browsers = [
            issue["browser"] for issue in credential_issues
            if issue.get("reason") == "permission_denied"
        ]
        if auth_failures:
            print("Error fetching bookshelf: available WeRead credentials are expired.")
            expired_sources = []
            for candidate in auth_failures:
                if candidate["source"] == "browser":
                    expired_sources.append(candidate["browser"])
                else:
                    expired_sources.append(".env")
            if expired_sources:
                print(f"  → 已检测到但失效的来源：{', '.join(expired_sources)}")
            if permission_denied_browsers:
                print(
                    "  → 同时检测到这些浏览器的 cookie 因系统权限无法读取："
                    + ", ".join(permission_denied_browsers)
                )
            print("  → 如果你现在登录的是 Safari，请改在 Chrome 登录微信读书后再运行同步。")
            print("  → 如果仍然失败，再从 DevTools -> Application -> Cookies 手动获取 wr_skey。")
            sys.exit(1)
        print(f"Error fetching bookshelf: {last_error}")
        sys.exit(1)

    if used_candidate and used_candidate["source"] == "browser":
        print(f"Using browser cookie from {used_candidate['browser']}.")
    elif used_candidate:
        print("Using WR_SKEY from .env.")

    selection_source = "shelf"
    notebook_books = []
    try:
        notebook_books = get_notebook_books()
    except Exception as e:
        print(f"Notebook index unavailable, fallback to shelf ordering: {e}")

    last_sync_ts = iso_to_timestamp(state["sync"].get("last_sync_at"))
    if args.full_rescan:
        changed_books = []
    elif notebook_books:
        changed_books = pick_books_changed_since(
            notebook_books,
            last_sync_ts,
            _notebook_sort_key,
        )
    else:
        changed_books = pick_books_changed_since(
            books,
            last_sync_ts,
            _book_sort_key,
        )

    if notebook_books:
        selection_source = "notebook"
        print(f"Found {len(notebook_books)} notebook book(s).")
        if changed_books:
            books = changed_books
            print(
                "Scanning "
                f"{len(books)} annotated book(s) opened since the last sync."
            )
        elif args.full_rescan or not last_sync_ts:
            books = pick_recent_notebook_books(notebook_books, args.limit)
            if args.full_rescan:
                print(f"Scanning the most recent {len(books)} annotated book(s) (full rescan).")
            else:
                print(f"Scanning the most recent {len(books)} annotated book(s) (first run).")
        else:
            print("No notebook books changed since the last sync.")
            print("Done. 0 book(s) need scanning.")
            return
    else:
        print(f"Found {len(books)} book(s) on shelf.")
        if changed_books:
            books = changed_books
            print(
                "Scanning "
                f"{len(books)} shelf book(s) opened since the last sync."
            )
        elif args.full_rescan or not last_sync_ts:
            books = pick_recent_books(books, args.limit)
            if args.full_rescan:
                print(f"Scanning the most recent {len(books)} book(s) from shelf order (full rescan).")
            else:
                print(f"Scanning the most recent {len(books)} book(s) from shelf order (first run).")
        else:
            print("No shelf books changed since the last sync.")
            print("Done. 0 book(s) need scanning.")
            return

    for idx, book_entry in enumerate(books, start=1):
        book = _book_metadata(book_entry)
        book_title = book.get("title", book.get("bookId", "未知书籍"))
        sort_key = _notebook_sort_key(book_entry) if selection_source == "notebook" else _book_sort_key(book_entry)
        sort_desc = ts_to_datetime(sort_key) if sort_key else "unknown"
        label = "lastReadDate" if selection_source == "notebook" else "updateTime"
        print(f"  {idx:>2}. 《{book_title}》 ({label}: {sort_desc})")

    last_item_create_time = state["sync"].get("last_item_create_time")
    if args.full_rescan:
        min_create_time = None
        print("Sync mode: full rescan.")
    elif last_item_create_time:
        min_create_time = int(last_item_create_time)
        print(
            "Sync mode: incremental "
            f"(only items after {ts_to_datetime(min_create_time)})."
        )
    else:
        min_create_time = None
        print("Sync mode: first run for WeRead, importing all items from the scanned books.")

    try:
        grouped, stats = collect_all(books, min_create_time=min_create_time)
    except WereadAuthError:
        print("Error fetching highlights or notes: WR_SKEY may have expired.")
        print("  → Please refresh wr_skey from weread.qq.com and update .env.")
        sys.exit(1)

    total_days = len(grouped)
    total_items = sum(len(v) for v in grouped.values())
    print(
        "Fetched "
        f"{stats['fetched_highlights']} highlight(s) and {stats['fetched_notes']} note(s); "
        "kept "
        f"{stats['kept_highlights']} new highlight(s) and {stats['kept_notes']} new note(s)."
    )
    print(f"Collected {total_items} items across {total_days} day(s).")

    created, updated = save_daily_notes(grouped)
    print(f"\nDone. {created} new note(s), {updated} updated note(s) in 00_Source Materials/微信读书/")

    state["sync"]["last_sync_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    state["sync"]["last_mode"] = "full_rescan" if args.full_rescan else "incremental"
    state["sync"]["last_scanned_book_count"] = len(books)
    state["sync"]["last_new_item_count"] = total_items
    if stats["newest_seen_create_time"]:
        state["sync"]["last_item_create_time"] = int(stats["newest_seen_create_time"])
    save_state(state)


if __name__ == "__main__":
    main()
