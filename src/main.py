from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import sqlite3
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from core.ai import LoreClient, LoreEntry, merge_entries
from core.wiki import get_lore_sections


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a Kobo custom lore dictionary via MediaWiki + Gemini."
    )
    parser.add_argument("--title", required=True, help="Book or series title")
    parser.add_argument("--author", required=True, help="Author name")
    parser.add_argument(
        "--cutoff", default="", help="Spoiler limit, e.g. 'Book 1 Ch 12'"
    )
    parser.add_argument("--terms", default="", help="Comma-separated focus terms")
    parser.add_argument(
        "--terms-file",
        "--term-file",
        dest="terms_file",
        type=Path,
        default=None,
        help="Optional newline-separated terms",
    )
    parser.add_argument(
        "--max-chunks", type=int, default=4, help="Max Gemini compilation chunks"
    )
    parser.add_argument(
        "--wiki-url",
        default="https://en.wikipedia.org/w/api.php",
        help="MediaWiki api.php URL",
    )
    parser.add_argument(
        "--out-dir", type=Path, default=Path("build"), help="Output directory"
    )
    parser.add_argument(
        "--db", type=Path, default=Path("lore_cache.sqlite"), help="SQLite cache path"
    )
    parser.add_argument(
        "--dictgen-bin",
        default=default_dictgen_bin(),
        help="Path to Kobo-compatible dictgen binary",
    )
    parser.add_argument("--refresh", action="store_true", help="Bypass SQLite cache")
    parser.add_argument(
        "--skip-dictgen", action="store_true", help="Stop after JSON and .df generation"
    )
    return parser.parse_args()


def load_terms(args: argparse.Namespace) -> list[str]:
    terms = [
        t.strip() for t in (getattr(args, "terms", "") or "").split(",") if t.strip()
    ]
    terms_file = getattr(args, "terms_file", None) or getattr(args, "term_file", None)
    if terms_file:
        terms_path = Path(terms_file)
        if terms_path.is_file():
            file_terms = [
                line.strip()
                for line in terms_path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
            seen = {t.lower() for t in terms}
            for item in file_terms:
                if item.lower() not in seen:
                    terms.append(item)
                    seen.add(item.lower())
    return terms


def main() -> None:
    args = parse_args()
    terms = load_terms(args)
    cache_key = make_cache_key(
        args.title, args.author, args.cutoff, args.wiki_url, terms
    )

    conn = init_db(args.db)
    try:
        row = (
            None
            if args.refresh
            else conn.execute(
                "SELECT source_tier, sources_json, entries_json FROM lore_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        )

        entries: list[LoreEntry] | None = None
        source_tier = ""
        sources: list[str] = []

        if row:
            source_tier, sources_json, entries_json = row
            try:
                sources = json.loads(sources_json)
                entries = [validate_entry(item) for item in json.loads(entries_json)]
            except (ValidationError, json.JSONDecodeError, TypeError):
                entries = None

        if entries is None:
            sections = get_lore_sections(args.title, api_url=args.wiki_url)
            context = format_wiki_context(sections)

            client = LoreClient()
            try:
                if len(context.strip()) >= 500:
                    source_tier = "mediawiki"
                    sources = [args.wiki_url]
                else:
                    context, sources = client.research_lore_brief(
                        title=args.title,
                        author=args.author,
                        spoiler_cutoff=args.cutoff or None,
                    )
                    source_tier = "web_grounded"

                entries = client.compile_entries_chunked(
                    title=args.title,
                    author=args.author,
                    source_context=context,
                    terms=terms or None,
                    spoiler_cutoff=args.cutoff or None,
                    max_chunks=max(1, args.max_chunks),
                )
            finally:
                client.close()

            conn.execute(
                """
                INSERT OR REPLACE INTO lore_cache
                    (cache_key, title, author, cutoff, source_tier, sources_json, entries_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cache_key,
                    args.title,
                    args.author,
                    args.cutoff,
                    source_tier,
                    json.dumps(sources),
                    json.dumps([dump_entry(e) for e in entries]),
                ),
            )
            conn.commit()
    finally:
        conn.close()

    slug = (
        "".join(ch if ch.isalnum() else "_" for ch in args.title.lower()).strip("_")
        or "lore"
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)

    json_path = args.out_dir / f"{slug}_entries.json"
    df_path = args.out_dir / f"{slug}.df"
    zip_path = args.out_dir / f"dicthtml-{slug}.zip"

    payload = {
        "title": args.title,
        "author": args.author,
        "cutoff": args.cutoff,
        "source_tier": source_tier,
        "sources": sources,
        "entries": [dump_entry(e) for e in entries],
    }
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    alias_count = write_dictfile(entries, df_path)

    if not args.skip_dictgen:
        run_dictgen(df_path, zip_path, args.dictgen_bin)
        print(
            f"wrote {json_path}, {df_path} and {zip_path} "
            f"({source_tier}, {len(entries)} entries, {alias_count} aliases)"
        )
    else:
        print(
            f"wrote {json_path} and {df_path}"
            f"({source_tier}, {len(entries)}, {alias_count} aliases)"
        )


if __name__ == "__main__":
    main()
