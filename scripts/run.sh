#!/usr/bin/env bash
# MindForge 一键同步入口
# 用法：
#   ./scripts/run.sh                    # 同步飞书 + Telegram
#   ./scripts/run.sh feishu             # 仅同步飞书
#   ./scripts/run.sh telegram           # Telegram：先 ingest raw，再 compile
#   ./scripts/run.sh telegram-ingest    # 仅拉取 Telegram raw
#   ./scripts/run.sh telegram-compile   # 仅从 Telegram raw 编译视图
#   ./scripts/run.sh telegram-import    # 导入 Telegram Desktop export 到 raw
#   ./scripts/run.sh weread             # 同步微信读书划线与笔记
#   ./scripts/run.sh retag              # 全量重生成 source note tags 并重建 06_Tags/
#   ./scripts/run.sh test               # Telegram 测试模式（本地 test_data.json）

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VAULT_DIR="$(dirname "$SCRIPT_DIR")"

# 优先使用 vault 根目录下的 .env
ENV_FILE="$VAULT_DIR/.env"
if [[ -f "$ENV_FILE" ]]; then
    export $(grep -v '^#' "$ENV_FILE" | grep -v '^$' | xargs)
fi

MODE="${1:-all}"
if [[ $# -gt 0 ]]; then
    shift
fi
ARGS=("$@")

run_feishu() {
    echo "── 飞书同步 ──────────────────────────────"
    python3 "$SCRIPT_DIR/fetch_feishu.py"
}

run_telegram() {
    run_telegram_ingest
    echo ""
    run_telegram_compile
}

run_telegram_ingest() {
    echo "── Telegram Raw Ingest ───────────────────"
    python3 "$SCRIPT_DIR/ingest_telegram.py"
}

run_telegram_compile() {
    echo "── Telegram Compile ──────────────────────"
    if (( ${#ARGS[@]} )); then
        python3 "$SCRIPT_DIR/compile_telegram.py" "${ARGS[@]}"
    else
        python3 "$SCRIPT_DIR/compile_telegram.py"
    fi
}

run_telegram_import() {
    echo "── Telegram Desktop Import ───────────────"
    if (( ${#ARGS[@]} )); then
        python3 "$SCRIPT_DIR/import_telegram_export.py" "${ARGS[@]}"
    else
        python3 "$SCRIPT_DIR/import_telegram_export.py"
    fi
}

run_weread() {
    echo "── 微信读书同步 ───────────────────────────"
    if (( ${#ARGS[@]} )); then
        python3 "$SCRIPT_DIR/fetch_weread.py" "${ARGS[@]}"
    else
        python3 "$SCRIPT_DIR/fetch_weread.py"
    fi
}

run_retag() {
    echo "── 全量重生成 Tags ───────────────────────"
    if (( ${#ARGS[@]} )); then
        python3 "$SCRIPT_DIR/regenerate_tags.py" "${ARGS[@]}"
    else
        python3 "$SCRIPT_DIR/regenerate_tags.py"
    fi
}

run_telegram_test() {
    echo "── Telegram 测试模式 ─────────────────────"
    python3 "$SCRIPT_DIR/fetch_telegram.py" --test
}

case "$MODE" in
    feishu)            run_feishu ;;
    telegram)          run_telegram ;;
    telegram-ingest)   run_telegram_ingest ;;
    telegram-compile)  run_telegram_compile ;;
    telegram-import)   run_telegram_import ;;
    weread)            run_weread ;;
    retag)             run_retag ;;
    test)              run_telegram_test ;;
    all)
        run_feishu
        echo ""
        run_telegram
        ;;
    *)
        echo "用法: $0 [feishu|telegram|telegram-ingest|telegram-compile|telegram-import|weread|retag|test|all]"
        exit 1
        ;;
esac

echo ""
echo "✅ MindForge 同步完成"
