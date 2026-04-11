#!/usr/bin/env python3
"""
Compile Telegram raw archive records into daily notes, journal links, and trackers.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from fetch_telegram import (  # noqa: E402
    classify_message,
    detect_weight_type,
    extract_weight,
    has_weight_signal,
    process_messages,
)
from telegram_raw import load_raw_records, load_state, now_iso, save_state  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(
        description="Compile Telegram raw archive into MindForge notes."
    )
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
        "--all",
        action="store_true",
        help="Compile all raw Telegram records instead of only pending dates.",
    )
    return parser.parse_args()


def classify_messages_batch(texts):
    categories = []

    for text in texts:
        if has_weight_signal(text):
            categories.append("体重")
        else:
            categories.append(classify_message(text))
    return categories


def dedupe_records(records):
    deduped = {}
    for record in records:
        source_id = record.get("source_id")
        if not source_id:
            continue
        deduped[source_id] = record
    return sorted(deduped.values(), key=lambda item: (item["timestamp"], item["source_id"]))


def main():
    args = parse_args()
    state = load_state()
    from_date = args.from_date
    to_date = args.to_date
    if not args.all and not from_date and not to_date:
        pending_dates = sorted(state["bot_api"].get("pending_compile_dates", []))
        if pending_dates:
            from_date = pending_dates[0]
            to_date = pending_dates[-1]
        else:
            print("No pending Telegram compile work.")
            return

    records = dedupe_records(load_raw_records(from_date, to_date))
    if not records:
        print("No Telegram raw records found.")
        return

    texts = [record.get("text", "").strip() for record in records]
    categories = classify_messages_batch(texts)

    by_date = {}
    cats_by_date = {}
    weight_by_date = {}
    period_by_date = {}
    exercise_by_date = {}

    for idx, record in enumerate(records):
        date_str = record["date"]
        time_str = record["time"]
        text = texts[idx]
        category = categories[idx]

        by_date.setdefault(date_str, []).append((time_str, category, text))
        cats_by_date.setdefault(date_str, set()).add(category)

        if category == "体重":
            weight_type = detect_weight_type(text, time_str)
            weight = extract_weight(text)
            if weight is not None:
                weight_by_date.setdefault(date_str, []).append((weight_type, weight))
        if category == "生理期":
            period_by_date[date_str] = text
        if category == "运动":
            exercise_by_date.setdefault(date_str, []).append(text)

    total = process_messages(
        by_date, cats_by_date, weight_by_date, period_by_date, exercise_by_date
    )
    compiled_dates = sorted(by_date.keys())
    pending_dates = set(state["bot_api"].get("pending_compile_dates", []))
    pending_dates.difference_update(compiled_dates)
    state["bot_api"]["pending_compile_dates"] = sorted(pending_dates)
    state["compile"]["last_compile_at"] = now_iso()
    save_state(state)
    print(
        f"Compiled {len(records)} raw Telegram record(s) across "
        f"{len(by_date)} day(s). Processed {total} message(s)."
    )


if __name__ == "__main__":
    main()
