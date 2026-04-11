# MindForge

MindForge is an Obsidian-based personal knowledge operating system template.

It connects daily capture, external content archiving, and long-term knowledge synthesis:

- Telegram messages compile into Daily notes, Journal pages, and health trackers.
- Feishu/Lark messages archive links and text into source notes.
- WeRead highlights sync into reading source notes.
- Source notes and daily records can be compiled into long-term Knowledge, Questions, Essays, and weekly reviews.

## Privacy Boundary

This repository is prepared as a template. Personal vault content is intentionally ignored by Git:

- `00_Source Materials/`
- `01_Daily/`
- `02_Journal/`
- `03_Main/Knowledge/`, `03_Main/Questions/`, `03_Main/Essays/`, `03_Main/周回顾/`
- `06_Tags/`
- `scripts/data/`
- `scripts/logs/`
- `.env`, `.obsidian/`, `.claude/`

The public repository keeps only the framework, scripts, templates, docs, and empty directory skeletons.

## Quick Start

1. Install Python dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

2. Create local credentials:

   ```bash
   cp .env.example .env
   ```

3. Fill in the values in `.env`.

4. Run one of the sync commands:

   ```bash
   ./scripts/run.sh telegram
   ./scripts/run.sh feishu
   ./scripts/run.sh weread
   ```

## Common Commands

```bash
./scripts/run.sh                 # Feishu + Telegram
./scripts/run.sh feishu          # Feishu only
./scripts/run.sh telegram        # Telegram raw ingest + compile
./scripts/run.sh telegram-ingest # Telegram raw ingest only
./scripts/run.sh telegram-compile # Compile Telegram raw archive
./scripts/run.sh weread          # WeRead highlights and notes
./scripts/run.sh retag           # Regenerate tag indexes
```

## Directory Map

```text
00_Source Materials/  External source notes
01_Daily/             Telegram-compiled daily notes
02_Journal/           Daily aggregation and trackers
03_Main/              Long-term Knowledge, Essays, Questions, weekly reviews
04_Templates/         Obsidian note templates
05_Index/             User manual, system docs, indexes
06_Tags/              Generated tag index pages
scripts/              Sync and compilation scripts
```

## Local Configuration

MindForge uses `.env` for credentials and local preferences. Do not commit `.env`.

Optional variables:

- `VAULT_PATH`: override the vault root path.
- `MINDFORGE_USE_CODEX`: enable local Codex-based analysis helpers.
- `MINDFORGE_CODEX_MODEL`: choose the local Codex model used by helper scripts.
- `MINDFORGE_HEALTH_CONTEXT`: add private local health context for weight feedback.

The launchd plist files in `scripts/launchd/` use placeholder absolute paths. Replace `/ABSOLUTE/PATH/TO/MindForge` before installing them into `~/Library/LaunchAgents/`.

## License

MIT
