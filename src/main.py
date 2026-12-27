from __future__ import annotations

import argparse
from pathlib import Path

from core.pipeline import (
    BuildConfig,
    build_dictionary,
    default_dictgen_bin,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a Kobo custom lore dictionary via MediaWiki + Gemini."
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        help="Open the interactive terminal user interface",
    )
    parser.add_argument("--title", help="Book or series title")
    parser.add_argument("--author", help="Author name")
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
    if args.tui:
        from tui import LoreDictTui

        LoreDictTui().run()
        return
    if not args.title or not args.author:
        raise SystemExit("the following arguments are required: --title, --author")
    result = build_dictionary(
        BuildConfig(
            title=args.title,
            author=args.author,
            cutoff=args.cutoff,
            terms=load_terms(args),
            wiki_url=args.wiki_url,
            max_chunks=args.max_chunks,
            out_dir=args.out_dir,
            db_path=args.db,
            dictgen_bin=args.dictgen_bin,
            refresh=args.refresh,
            skip_dictgen=args.skip_dictgen,
        )
    )
    zip_info = f", {result.zip_path}" if result.zip_path else ""
    print(
        f"Wrote {result.json_path}, {result.df_path}{zip_info} "
        f"({result.source_tier}, {len(result.entries)} entries, "
        f"{result.alias_count} aliases)"
    )


if __name__ == "__main__":
    main()
