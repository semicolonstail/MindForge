#!/usr/bin/env python3
"""
Ingest Telegram Bot API updates into the raw archive.
"""

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))

from telegram_raw import append_raw_records, load_state, now_iso, save_state  # noqa: E402
from utils import get_vault_path, load_env  # noqa: E402

load_env()

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL_ID = os.environ["TELEGRAM_CHANNEL_ID"]
VAULT = get_vault_path()


def api(method, params=None):
    query = ""
    if params:
        query = "?" + urllib.parse.urlencode(params)
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}{query}"
    with urllib.request.urlopen(url) as r:
        return json.loads(r.read())


def build_raw_record(update, post):
    ts = post["date"]
    dt = datetime.fromtimestamp(ts).astimezone()
    text = (post.get("text") or post.get("caption") or "").strip()
    if not text:
        return None

    chat_id = post["chat"]["id"]
    message_id = post["message_id"]
    return {
        "schema_version": 1,
        "source": "telegram",
        "ingest_method": "bot_api",
        "source_id": f"telegram:channel_post:{chat_id}:{message_id}",
        "update_id": update["update_id"],
        "chat_id": chat_id,
        "message_id": message_id,
        "timestamp": dt.isoformat(timespec="seconds"),
        "date": dt.strftime("%Y-%m-%d"),
        "time": dt.strftime("%H:%M"),
        "text": text,
        "raw_text": text,
        "has_media": any(
            key in post
            for key in (
                "photo",
                "video",
                "document",
                "animation",
                "voice",
                "audio",
                "sticker",
            )
        ),
        "ingested_at": now_iso(),
        "import_batch": None,
    }


def main():
    webhook_info = api("getWebhookInfo").get("result", {})
    if webhook_info.get("url"):
        raise RuntimeError(
            "Telegram webhook 已启用，Bot API 的 getUpdates 无法与 webhook 同时使用。"
            "请先删除 webhook，或改用 webhook 模式采集。"
        )

    state = load_state()
    offset = int(state.get("bot_api", {}).get("last_update_id") or 0)
    total_updates = 0
    total_records = 0

    while True:
        params = {
            "limit": "100",
            "allowed_updates": json.dumps(["channel_post"], ensure_ascii=False),
        }
        if offset:
            params["offset"] = str(offset)

        updates = api("getUpdates", params).get("result", [])
        if not updates:
            break

        total_updates += len(updates)
        page_records = []

        for update in updates:
            offset = update["update_id"] + 1
            post = update.get("channel_post")
            if not post or str(post["chat"]["id"]) != CHANNEL_ID:
                continue

            record = build_raw_record(update, post)
            if record:
                page_records.append(record)

        written_records = append_raw_records(page_records)
        total_records += len(written_records)
        if written_records:
            written_dates = sorted({record["date"] for record in written_records})
            pending_dates = set(state["bot_api"].get("pending_compile_dates", []))
            pending_dates.update(written_dates)
            state["bot_api"]["pending_compile_dates"] = sorted(pending_dates)
            state["bot_api"]["last_ingested_from_date"] = written_dates[0]
            state["bot_api"]["last_ingested_to_date"] = written_dates[-1]

        state["bot_api"]["last_update_id"] = offset
        state["bot_api"]["last_sync_at"] = now_iso()
        save_state(state)

        if len(updates) < 100:
            break

    if total_updates == 0:
        print("No new Telegram updates.")
        return

    print(
        f"Ingested {total_records} new raw record(s) from "
        f"{total_updates} Telegram update(s)."
    )


if __name__ == "__main__":
    main()
