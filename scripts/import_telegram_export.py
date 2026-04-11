#!/usr/bin/env python3
"""
Import Telegram Desktop exported JSON into the Telegram raw archive.
"""

import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))

from telegram_raw import (  # noqa: E402
    append_raw_records,
    archive_import_file,
    load_state,
    now_iso,
    register_import,
    save_state,
)


def flatten_export_text(value):
    if isinstance(value, str):
        return value.strip()

    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text", "")))
        return "".join(parts).strip()

    return ""


def parse_args():
    parser = argparse.ArgumentParser(
        description="Import Telegram Desktop result.json into the raw archive."
    )
    parser.add_argument("export_file", help="Path to Telegram Desktop result.json")
    parser.add_argument(
        "--from-date",
        dest="from_date",
        help="Inclusive start date in YYYY-MM-DD format",
    )
    parser.add_argument(
        "--to-date",
        dest="to_date",
        help="Inclusive end date in YYYY-MM-DD format",
    )
    parser.add_argument(
        "--batch-name",
        dest="batch_name",
        help="Optional import batch name",
    )
    return parser.parse_args()


def build_raw_record(chat_id, message):
    dt = datetime.fromisoformat(message["date"]).astimezone()
    text = flatten_export_text(message.get("text", ""))
    if not text:
        return None

    message_id = message.get("id")
    return {
        "schema_version": 1,
        "source": "telegram",
        "ingest_method": "desktop_export",
        "source_id": f"telegram:export:{chat_id}:{message_id}",
        "update_id": None,
        "chat_id": chat_id,
        "message_id": message_id,
        "timestamp": dt.isoformat(timespec="seconds"),
        "date": dt.strftime("%Y-%m-%d"),
        "time": dt.strftime("%H:%M"),
        "text": text,
        "raw_text": text,
        "has_media": bool(message.get("media_type") or message.get("file")),
        "ingested_at": now_iso(),
        "import_batch": None,
    }


def main():
    args = parse_args()
    with open(args.export_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    batch_name = args.batch_name or f"telegram-desktop-{datetime.now().strftime('%Y-%m-%d')}"
    archived_file = archive_import_file(args.export_file, batch_name)

    chat_id = data.get("id", "unknown")
    raw_records = []

    for message in data.get("messages", []):
        if message.get("type") != "message":
            continue

        record = build_raw_record(chat_id, message)
        if not record:
            continue

        if args.from_date and record["date"] < args.from_date:
            continue
        if args.to_date and record["date"] > args.to_date:
            continue

        record["import_batch"] = batch_name
        raw_records.append(record)

    written_records = append_raw_records(raw_records)
    written = len(written_records)
    if written_records:
        written_dates = sorted({record["date"] for record in written_records})
        state = load_state()
        pending_dates = set(state["bot_api"].get("pending_compile_dates", []))
        pending_dates.update(written_dates)
        state["bot_api"]["pending_compile_dates"] = sorted(pending_dates)
        state["bot_api"]["last_ingested_from_date"] = written_dates[0]
        state["bot_api"]["last_ingested_to_date"] = written_dates[-1]
        save_state(state)
    register_import(batch_name, archived_file)

    print(
        f"Imported {written} new Telegram raw record(s) from Desktop export "
        f"batch {batch_name}."
    )


if __name__ == "__main__":
    main()
