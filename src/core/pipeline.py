from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import sqlite3
import subprocess
import zipfile
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from core.ai import LoreClient, LoreEntry, merge_entries
from core.wiki import API_URL, get_lore_sections

SCHEMA_PROMPT_VERSION = "v2"


def validate_entry(item: dict[str, Any]) -> LoreEntry:
    if hasattr(LoreEntry, "model_validate"):
        return LoreEntry.model_validate(item)
    return LoreEntry.parse_obj(item)  # type: ignore[attr-defined]


def dump_entry(entry: LoreEntry) -> dict[str, Any]:
    if hasattr(entry, "model_dump"):
        return entry.model_dump()
    return entry.dict()  # type: ignore[attr-defined]


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lore_cache (
            cache_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            cutoff TEXT NOT NULL,
            source_tier TEXT NOT NULL,
            sources_json TEXT NOT NULL,
            entries_json TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def make_cache_key(
    title: str, author: str, cutoff: str, wiki_url: str, terms: list[str]
) -> str:
    payload = json.dumps(
        {
            "version": SCHEMA_PROMPT_VERSION,
            "title": title.strip().lower(),
            "author": author.strip().lower(),
            "cutoff": cutoff.strip().lower(),
            "wiki_url": wiki_url.strip().lower(),
            "terms": [t.strip().lower() for t in terms],
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def format_wiki_context(sections: list[dict[str, Any]], max_chars: int = 14000) -> str:
    parts: list[str] = []
    used = 0
    for sec in sections:
        header = f"[{sec.get('page_title', 'Wiki')}] " + ", ".join(
            sec.get("sections_found", [])
        )
        body = (sec.get("text") or "").strip()
        chunk = f"{header}\n{body}\n\n"
        if used + len(chunk) > max_chars:
            chunk = chunk[: max(0, max_chars - used)]
        if chunk:
            parts.append(chunk)
            used += len(chunk)
        if used >= max_chars:
            break
    return "".join(parts)


def write_dictfile(entries: list[LoreEntry], out_df: Path) -> int:
    lines: list[str] = []
    seen_heads: set[str] = set()
    used_aliases: set[str] = set()
    alias_count = 0

    for entry in merge_entries([entries]):
        head = " ".join(entry.term.split()).strip()
        if not head or head.lower() in seen_heads:
            continue
        seen_heads.add(head.lower())
        head_key = head.lower()
        used_aliases.add(head_key)

        lines.append(f"@ {head}")
        for alias in entry.aliases:
            clean_alias = " ".join(alias.split()).strip()
            alias_key = clean_alias.lower()
            if clean_alias and alias_key not in used_aliases:
                lines.append(f"& {clean_alias}")
                used_aliases.add(alias_key)
                alias_count += 1

        cat = html.escape(entry.category.strip() or "lore")
        pron = (
            f" - /{html.escape(entry.pronunciation.strip())}/"
            if entry.pronunciation.strip()
            else ""
        )
        meta_bits = [f"<i>{cat}{pron}</i>"]
        if entry.role_or_sigil.strip():
            meta_bits.append(f"<b>Tag:</b> {html.escape(entry.role_or_sigil.strip())}")
        if entry.affiliation.strip():
            meta_bits.append(
                f"<b>Affiliation:</b> {html.escape(entry.affiliation.strip())}"
            )
        if entry.key_ties:
            ties = ", ".join(
                html.escape(t.strip()) for t in entry.key_ties if t.strip()
            )
            if ties:
                meta_bits.append(f"<b>Ties:</b> {ties}")

        definition = html.escape(entry.short_def.strip())
        spoiler_note = "" if entry.spoiler_safe else " <b>[check cutoff]</b>"
        lines.append(": " + "<br>".join(meta_bits) + f"<br>{definition}{spoiler_note}")
        lines.append("")

    out_df.write_text("\n".join(lines), encoding="utf-8")
    return alias_count


def run_dictgen(df_path: Path, out_zip: Path, dictgen_bin: str) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()

    resolved_bin = (
        shutil.which(dictgen_bin) if shutil.which(dictgen_bin) else dictgen_bin
    )
    if not Path(resolved_bin).is_file():
        raise RuntimeError(
            f"Dictionary generator binary not found: {dictgen_bin}. "
            "Install dictgen-kobo or pass its path with --dictgen-bin."
        )

    help_result = subprocess.run(
        [resolved_bin, "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    help_text = help_result.stdout + help_result.stderr
    if "dictgen v" not in help_text or "--output" not in help_text:
        raise RuntimeError(
            f"{dictgen_bin} is not the Kobo-compatible dictgen utility. "
            "Install dictutil's dictgen-kobo binary and pass its path with "
            "--dictgen-bin."
        )

    result = subprocess.run(
        [resolved_bin, "-I", "remove", "-o", str(out_zip), str(df_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        out_zip.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(
            f"dictgen failed with exit code {result.returncode}"
            + (f": {detail}" if detail else "")
        )

    if not zipfile.is_zipfile(out_zip):
        out_zip.unlink(missing_ok=True)
        raise RuntimeError(
            f"{resolved_bin} did not create a valid ZIP dictionary. "
            "The installed 'dictgen' is likely the unrelated zxcvbn/zxcvbn-c "
            "utility. Use a Kobo-compatible dictionary generator and pass its "
            "binary with --dictgen-bin."
        )


def default_dictgen_bin() -> str:
    configured = os.environ.get("DICTGEN_BIN")
    if configured:
        return configured
    if getattr(sys, "frozen", False):
        packaged_bin = Path(sys._MEIPASS) / "bin" / "dictgen-kobo"
        if packaged_bin.is_file():
            return str(packaged_bin)
    project_bin = Path(__file__).resolve().parents[2] / ".venv" / "bin" / "dictgen-kobo"
    if project_bin.is_file():
        return str(project_bin)
    return "dictgen"


@dataclass
class BuildConfig:
    title: str
    author: str
    cutoff: str = ""
    terms: list[str] | None = None
    wiki_url: str = API_URL
    max_chunks: int = 4
    out_dir: Path = Path("build")
    db_path: Path = Path("lore_cache.sqlite")
    dictgen_bin: str = ""
    refresh: bool = False
    skip_dictgen: bool = False


@dataclass
class BuildResult:
    source_tier: str
    entries: list[LoreEntry]
    alias_count: int
    json_path: Path
    df_path: Path
    zip_path: Path | None
    cache_hit: bool


def build_dictionary(
    cfg: BuildConfig,
    log: Callable[[str], None] = print,
) -> BuildResult:
    terms = cfg.terms or []
    cache_key = make_cache_key(cfg.title, cfg.author, cfg.cutoff, cfg.wiki_url, terms)
    dictgen_bin = cfg.dictgen_bin or default_dictgen_bin()

    conn = init_db(cfg.db_path)
    cache_hit = False
    try:
        row = (
            None
            if cfg.refresh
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
                cache_hit = True
                log(f"cache hit ({source_tier}, {len(entries)} entries)")
            except (ValidationError, json.JSONDecodeError, TypeError):
                entries = None

        if entries is None:
            log(f"Fetching mediawiki lore from {cfg.wiki_url}")
            sections = get_lore_sections(cfg.title, api_url=cfg.wiki_url)
            context = format_wiki_context(sections)

            client = LoreClient()
            try:
                if len(context.strip()) >= 500:
                    source_tier = "mediawiki"
                    sources = [cfg.wiki_url]
                else:
                    log("Wiki thin/missing; running Gemini Google search fallback")
                    context, sources = client.research_lore_brief(
                        title=cfg.title,
                        author=cfg.author,
                        spoiler_cutoff=cfg.cutoff or None,
                    )
                    source_tier = "web_grounded"

                log(f"Compiling entries in up to {cfg.max_chunks} chunks")
                entries = client.compile_entries_chunked(
                    title=cfg.title,
                    author=cfg.author,
                    source_context=context,
                    terms=terms or None,
                    spoiler_cutoff=cfg.cutoff or None,
                    max_chunks=max(1, cfg.max_chunks),
                )
            finally:
                client.close()

            entries = merge_entries([entries])
            conn.execute(
                """
                INSERT OR REPLACE INTO lore_cache
                    (cache_key, title, author, cutoff, source_tier, sources_json, entries_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cache_key,
                    cfg.title,
                    cfg.author,
                    cfg.cutoff,
                    source_tier,
                    json.dumps(sources),
                    json.dumps([dump_entry(e) for e in entries]),
                ),
            )
            conn.commit()
    finally:
        conn.close()

    slug = (
        "".join(ch if ch.isalnum() else "_" for ch in cfg.title.lower()).strip("_")
        or "lore"
    )
    cfg.out_dir.mkdir(parents=True, exist_ok=True)

    json_path = cfg.out_dir / f"{slug}_entries.json"
    df_path = cfg.out_dir / f"{slug}.df"
    zip_path = cfg.out_dir / f"dicthtml-{slug}.zip"

    payload = {
        "title": cfg.title,
        "author": cfg.author,
        "cutoff": cfg.cutoff,
        "source_tier": source_tier,
        "sources": sources,
        "entries": [dump_entry(e) for e in entries],
    }
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    alias_count = write_dictfile(entries, df_path)

    compiled_zip: Path | None = None
    if not cfg.skip_dictgen:
        log(f"Running {dictgen_bin}")
        run_dictgen(df_path, zip_path, dictgen_bin)
        compiled_zip = zip_path

    return BuildResult(
        source_tier=source_tier,
        entries=entries,
        alias_count=alias_count,
        json_path=json_path,
        df_path=df_path,
        zip_path=compiled_zip,
        cache_hit=cache_hit,
    )


def recompile_from_json(
    json_path: Path,
    out_dir: Path,
    dictgen_bin: str,
    skip_dictgen: bool = False,
    log: Callable[[str], None] = print,
) -> BuildResult:
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    entries = [validate_entry(item) for item in payload.get("entries", [])]
    slug = json_path.stem.removesuffix("_entries") or "lore"
    out_dir.mkdir(parents=True, exist_ok=True)

    df_path = out_dir / f"{slug}.df"
    zip_path = out_dir / f"dicthtml-{slug}.zip"
    alias_count = write_dictfile(entries, df_path)
    log(f"Reqrote {df_path} ({len(entries)} entries, {alias_count} aliases)")

    compiled_zip: Path | None = None
    if not skip_dictgen:
        run_dictgen(df_path, zip_path, dictgen_bin)
        compiled_zip = zip_path
        log(f"Compiled {zip_path}")

    return BuildResult(
        source_tier=payload.get("source_tier", "json_edit"),
        entries=entries,
        alias_count=alias_count,
        json_path=json_path,
        df_path=df_path,
        zip_path=compiled_zip,
        cache_hit=True,
    )
