# Contributing

Thanks for helping improve MindForge.

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Before Opening a PR

- Do not commit `.env`, cookies, tokens, raw Telegram exports, personal notes, logs, or Obsidian workspace state.
- Keep user-facing docs in `05_Index/`.
- Keep note templates in `04_Templates/`.
- Keep generated and personal vault content out of Git.
- Run:

  ```bash
  python -m compileall scripts
  bash -n scripts/run.sh
  ```

## Documentation Split

- `AGENTS.md`: AI assistant rules and implementation constraints.
- `05_Index/00_Dashboard.md`: user-facing operating manual.
- `05_Index/01_MindForge_系统说明.md`: system design and current architecture.
- `CLAUDE.md`: compatibility pointer.
