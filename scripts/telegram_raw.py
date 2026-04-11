#!/usr/bin/env python3
"""
Shared helpers for Telegram raw archive storage.
"""

import glob
import json
import os
import shutil
from datetime import datetime

from utils import get_vault_path, load_env

load_env()

VAULT = get_vault_path()
DATA_DIR = os.path.join(VAULT, "scripts", "data", "telegram")
RAW_DIR = os.path.join(DATA_DIR, "raw")
IMPORTS_DIR = os.path.join(DATA_DIR, "imports")
STATE_FILE = os.path.join(DATA_DIR, "state.json")
LEGACY_OFFSET_FILE = os.path.join(VAULT, "scripts", ".telegram_last_update_id")


def ensure_dirs():
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(IMPORTS_DIR, exist_ok=True)


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def month_key(date_str):
    return date_str[:7]


def raw_path_for_date(date_str):
    return os.path.join(RAW_DIR, f"{month_key(date_str)}.jsonl")


def _legacy_last_update_id():
    if os.path.exists(LEGACY_OFFSET_FILE):
        try:
            return int(open(LEGACY_OFFSET_FILE, encoding="utf-8").read().strip())
        except Exception:
            return 0
    return 0


def load_state():
    ensure_dirs()
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
        except Exception:
            state = {}
    else:
        state = {}

    bot_api = state.setdefault("bot_api", {})
    bot_api.setdefault("last_update_id", _legacy_last_update_id())
    bot_api.setdefault("last_sync_at", None)
    bot_api.setdefault("pending_compile_dates", [])
    bot_api.setdefault("last_ingested_from_date", None)
    bot_api.setdefault("last_ingested_to_date", None)
    state.setdefault("compile", {}).setdefault("last_compile_at", None)
    state.setdefault("imports", {})
    return state


def save_state(state):
    ensure_dirs()
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def load_existing_source_ids(paths):
    seen = set()
    for path in paths:
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                source_id = record.get("source_id")
                if source_id:
                    seen.add(source_id)
    return seen


def append_raw_records(records):
    ensure_dirs()
    if not records:
        return []

    grouped = {}
    for record in records:
        path = raw_path_for_date(record["date"])
        grouped.setdefault(path, []).append(record)

    written_records = []
    for path, month_records in grouped.items():
        existing_ids = load_existing_source_ids([path])
        pending = []
        for record in sorted(month_records, key=lambda item: (item["timestamp"], item["source_id"])):
            source_id = record.get("source_id")
            if source_id and source_id in existing_ids:
                continue
            if source_id:
                existing_ids.add(source_id)
            pending.append(record)

        if not pending:
            continue

        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            for record in pending:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                written_records.append(record)

    return written_records


def load_raw_records(from_date=None, to_date=None):
    ensure_dirs()
    records = []
    for path in sorted(glob.glob(os.path.join(RAW_DIR, "*.jsonl"))):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                date_str = record.get("date", "")
                if from_date and date_str < from_date:
                    continue
                if to_date and date_str > to_date:
                    continue
                records.append(record)
    return records


def archive_import_file(source_file, batch_name):
    ensure_dirs()
    batch_dir = os.path.join(IMPORTS_DIR, batch_name)
    os.makedirs(batch_dir, exist_ok=True)
    destination = os.path.join(batch_dir, os.path.basename(source_file))
    shutil.copy2(source_file, destination)
    return destination


def register_import(batch_name, source_file):
    state = load_state()
    state.setdefault("imports", {})[batch_name] = {
        "imported_at": now_iso(),
        "source_file": source_file,
    }
    save_state(state)
