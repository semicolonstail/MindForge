#!/usr/bin/env python3
"""
Regenerate tags for all source notes using the local Codex backend,
then rebuild the flat tag index.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from codex_ai import generate_tags
from tag_index import (
    extract_summary,
    iter_source_note_paths,
    read_source_note,
    rebuild_tag_index,
    write_source_note,
)


def parse_args():
    parser = argparse.ArgumentParser(description="Regenerate MindForge source-note tags.")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Only process the first N source notes (0 means all).",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    paths = list(iter_source_note_paths())
    if args.limit > 0:
        paths = paths[: args.limit]

    print("── 全量重生成 Tags ───────────────────────")
    print(f"Source notes: {len(paths)}")

    updated = 0
    for path in paths:
        frontmatter, body = read_source_note(path)
        title = str(frontmatter.get("title", "")).strip()
        source = str(frontmatter.get("source", "")).strip()
        source_type = str(frontmatter.get("source_type", "")).strip()
        url = str(frontmatter.get("url", "")).strip()
        summary = extract_summary(body)

        tags = generate_tags(
            title=title,
            source=source,
            source_type=source_type,
            body=body,
            summary=summary,
            url=url,
        )

        if tags != list(frontmatter.get("tags", [])):
            frontmatter["tags"] = tags
            write_source_note(path, frontmatter, body)
            updated += 1
            print(f"  updated {path.name}: {', '.join(tags)}")
        else:
            print(f"  keep    {path.name}: {', '.join(tags)}")

    rebuild_tag_index()
    print(f"\nDone. {updated} note(s) updated, tag index rebuilt.")


if __name__ == "__main__":
    main()
