#!/usr/bin/env python3
"""
Helpers for MindForge source-note frontmatter and categorized tag index management.
"""

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from codex_ai import classify_tag_category
from utils import get_vault_path

VAULT = get_vault_path()
SOURCE_ROOT = Path(VAULT) / "00_Source Materials"
TAGS_ROOT = Path(VAULT) / "06_Tags"

PREFERRED_FRONTMATTER_ORDER = [
    "source",
    "source_type",
    "capture_method",
    "capture_status",
    "source_id",
    "title",
    "date",
    "time",
    "url",
    "tags",
]


@dataclass
class SourceNoteRecord:
    path: Path
    relative_path: str
    source: str
    title: str
    date: str
    tags: list[str]


def split_frontmatter(content):
    if not content.startswith("---\n"):
        return "", content
    end = content.find("\n---\n", 4)
    if end == -1:
        return "", content
    frontmatter = content[4:end]
    body = content[end + 5 :]
    return frontmatter, body


def parse_frontmatter(frontmatter_text):
    data = {}
    lines = frontmatter_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
        if not match:
            i += 1
            continue
        key, raw_value = match.groups()
        if raw_value == "":
            items = []
            j = i + 1
            while j < len(lines) and re.match(r"^\s*-\s+", lines[j]):
                items.append(re.sub(r"^\s*-\s+", "", lines[j]).strip())
                j += 1
            data[key] = items
            i = j
            continue
        value = raw_value.strip()
        if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")
        ):
            value = value[1:-1]
        data[key] = value
        i += 1
    return data


def quote_yaml_scalar(value):
    value = "" if value is None else str(value)
    if value == "":
        return ""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def dump_frontmatter(data):
    lines = ["---"]
    remaining_keys = [k for k in data.keys() if k not in PREFERRED_FRONTMATTER_ORDER]
    ordered_keys = [k for k in PREFERRED_FRONTMATTER_ORDER if k in data] + sorted(remaining_keys)

    for key in ordered_keys:
        value = data[key]
        if isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                lines.append(f"  - {item}")
        else:
            if value == "":
                lines.append(f"{key}: ")
            else:
                lines.append(f"{key}: {quote_yaml_scalar(value)}")
    lines.append("---")
    return "\n".join(lines)


def read_source_note(path):
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    frontmatter_text, body = split_frontmatter(content)
    frontmatter = parse_frontmatter(frontmatter_text)
    return frontmatter, body


def write_source_note(path, frontmatter, body):
    path = Path(path)
    content = dump_frontmatter(frontmatter) + "\n\n" + body.lstrip("\n")
    path.write_text(content, encoding="utf-8")


def extract_summary(body):
    match = re.search(r"^## 摘要\s*\n+(.*?)(?:\n## |\Z)", body, re.S | re.M)
    return match.group(1).strip() if match else ""


def detect_display_title(path, frontmatter, body):
    title = str(frontmatter.get("title", "")).strip()
    if title:
        return title
    book_match = re.search(r"^##\s+《(.+?)》", body, re.M)
    if book_match:
        return book_match.group(1).strip()
    stem = Path(path).stem
    return re.sub(r"^\d{4}-\d{2}-\d{2}-", "", stem).strip()


def extract_date(frontmatter, path):
    date_value = str(frontmatter.get("date", ""))
    match = re.search(r"\d{4}-\d{2}-\d{2}", date_value)
    if match:
        return match.group(0)
    stem = Path(path).stem
    match = re.match(r"^(\d{4}-\d{2}-\d{2})-", stem)
    return match.group(1) if match else ""


def iter_source_note_paths():
    if not SOURCE_ROOT.exists():
        return []
    return sorted(SOURCE_ROOT.rglob("*.md"))


def build_source_note_record(path):
    frontmatter, body = read_source_note(path)
    rel = path.relative_to(VAULT).with_suffix("")
    return SourceNoteRecord(
        path=Path(path),
        relative_path=str(rel),
        source=str(frontmatter.get("source", "")).strip(),
        title=detect_display_title(path, frontmatter, body),
        date=extract_date(frontmatter, path),
        tags=list(frontmatter.get("tags", [])),
    )


def safe_tag_filename(tag):
    cleaned = re.sub(r'[\\/:*?"<>|]', "-", tag).strip()
    cleaned = re.sub(r"\s+", "-", cleaned)
    return cleaned or "未命名标签"


def safe_category_name(category):
    cleaned = re.sub(r'[\\/:*?"<>|]', "-", str(category or "").strip())
    cleaned = re.sub(r"\s+", "", cleaned)
    return cleaned or "待整理"


def note_link(relative_note_path, title, date_str):
    if date_str:
        return f"- [[{relative_note_path}|{title}]] `{date_str}`"
    return f"- [[{relative_note_path}|{title}]]"


def find_existing_tag_path(tag):
    if not TAGS_ROOT.exists():
        return None
    filename = f"{safe_tag_filename(tag)}.md"
    for path in TAGS_ROOT.rglob(filename):
        if path.is_file():
            return path
    return None


def tag_path_for(tag, category):
    return TAGS_ROOT / safe_category_name(category) / f"{safe_tag_filename(tag)}.md"


def detect_or_choose_category(tag, note_titles=None):
    existing = find_existing_tag_path(tag)
    if existing is not None:
        return existing.parent.name
    return classify_tag_category(tag, note_titles=note_titles or [])


def append_note_to_tag_index(relative_note_path, title, date_str, tags):
    TAGS_ROOT.mkdir(parents=True, exist_ok=True)
    link = note_link(relative_note_path, title, date_str)

    for tag in tags:
        category = detect_or_choose_category(tag, note_titles=[title])
        tag_path = tag_path_for(tag, category)
        tag_path.parent.mkdir(parents=True, exist_ok=True)
        if tag_path.exists():
            content = tag_path.read_text(encoding="utf-8")
            if link not in content:
                content = content.rstrip("\n") + f"\n{link}\n"
                tag_path.write_text(content, encoding="utf-8")
        else:
            tag_path.write_text(
                f"---\ntype: tag\ncategory: {category}\ntag: {tag}\n---\n\n## 相关笔记\n\n{link}\n",
                encoding="utf-8",
            )


def clear_tag_index():
    if TAGS_ROOT.exists():
        for child in TAGS_ROOT.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    TAGS_ROOT.mkdir(parents=True, exist_ok=True)


def rebuild_tag_index():
    clear_tag_index()
    notes = [build_source_note_record(path) for path in iter_source_note_paths()]
    tag_map = {}
    for note in notes:
        for tag in note.tags:
            tag_map.setdefault(tag, []).append(note)

    for tag in sorted(tag_map.keys()):
        entries = sorted(
            tag_map[tag],
            key=lambda note: (note.date or "", note.title),
            reverse=True,
        )
        category = classify_tag_category(tag, note_titles=[note.title for note in entries[:5]])
        tag_path = tag_path_for(tag, category)
        tag_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"---\ntype: tag\ncategory: {category}\ntag: {tag}\n---", "", "## 相关笔记", ""]
        for note in entries:
            lines.append(note_link(note.relative_path, note.title, note.date))
        tag_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
