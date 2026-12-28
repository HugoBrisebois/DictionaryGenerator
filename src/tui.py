from __future__ import annotations

from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Log,
)

from core.pipeline import BuildConfig, BuildResult, build_dictionary

WIKI_PRESETS = {
    "wikipedia": "https://en.wikipedia.org/w/api.php",
    "dune": "https://dune.fandom.com/api.php",
    "awoiaf": "https://awoiaf.westeros.org/api.php",
}


class LoreDictTui(App[None]):
    BINDINGS = [
        ("ctrl+b", "start_build", "Build Dictionary"),
    ]

    CSS = """
    Screen { layout: horizontal; }
    #sidebar { width: 44; height: 1fr; padding: 1 2; border-right: solid $primary; overflow-y: auto; }
    #main { padding: 1 2; }
    #entries { height: 1fr; }
    #log { height: 12; border-top: solid $secondary; }
    Input, Button, Checkbox { margin-bottom: 1; }
    #build { width: 100%; margin-bottom: 1; }
    """

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Button("Build Dictionary", id="build", variant="primary")
                yield Label("Book & spoiler Cutoff")
                yield Input(id="title", placeholder="Title (e.g. Dune)")
                yield Input(id="author", placeholder="Author (e.g. Frank Herbert)")
                yield Input(id="cutoff", placeholder="Spoiler cutoff (optional)")
                yield Input(id="terms", placeholder="Focus terms (comma-separated)")
                yield Input(
                    id="wiki_url",
                    value=WIKI_PRESETS["wikipedia"],
                    placeholder="MediaWiki api.php URL",
                )
                with Horizontal():
                    yield Button("wikipedia", id="preset_wiki")
                    yield Button("Dune", id="preset_dune")
                    yield Button("AWOIAF", id="preset_awaoiaf")
                yield Input(id="chunks", value="4", placeholder="Max chunks (1-8)")
                yield Checkbox("Refresh cache (--refresh)", id="refresh")
                yield Checkbox("Skip dictgen (--skip-dictgen)", id="skip_dictgen")
            with Vertical(id="main"):
                yield DataTable(id="entries")
                yield Log(id="log", highlight=True)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#entries", DataTable)
        table.add_column("Term")
        table.add_column("Category")
        table.add_column("Affiliation")
        table.add_column("Aliases")

    def action_start_build(self) -> None:
        self.start_build()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        wiki_input = self.query_one("#wiki_url", Input)
        if event.button.id == "preset_wiki":
            wiki_input.value = WIKI_PRESETS["wikipedia"]
        elif event.button.id == "preset_dune":
            wiki_input.value = WIKI_PRESETS["dune"]
        elif event.button.id == "preset_awoiaf":
            wiki_input.value = WIKI_PRESETS["awoiaf"]
        elif event.button.id == "build":
            self.start_build()

    def start_build(self) -> None:
        title = self.query_one("#title", Input).value.strip()
        author = self.query_one("#author", Input).value.strip()
        log = self.query_one("#log", Log)
        if not title or not author:
            log.write_line("Error: Title and Author are required")
            return

        terms_raw = self.query_one("#terms", Input).value
        terms = [t.strip() for t in terms_raw.split(",") if t.strip()]
        try:
            max_chunks = max(
                1, int(self.query_one("#chunks", Input).value.strip() or "4")
            )
        except ValueError:
            max_chunks = 4

        cfg = BuildConfig(
            title=title,
            author=author,
            cutoff=self.query_one("#cutoff", Input).value.strip(),
            terms=terms,
            wiki_url=self.query_one("#wiki_url", Input).value.strip()
            or WIKI_PRESETS["wikipedia"],
            max_chunks=max_chunks,
            out_dir=Path("build"),
            db_path=Path("lore_cache.sqlite"),
            refresh=self.query_one("#refresh", Checkbox).value,
            skip_dictgen=self.query_one("#skip_dictgen", Checkbox).value,
        )
        self.query_one("#build", Button).disabled = True
        log.write_line(f"Starting build for '{title}'")
        self._run_build_worker(cfg)

    @work(thread=True)
    def _run_build_worker(self, cfg: BuildConfig) -> None:
        log = self.query_one("#log", Log)
        try:
            result = build_dictionary(
                cfg, log=lambda msg: self.call_from_thread(log.write_line, msg)
            )
            self.call_from_thread(self._on_build_done, result)
        except Exception as exc:
            self.call_from_thread(log.write_line, f"FAILED: {exc}")
            self.call_from_thread(self._set_build_enabled, True)

    def _on_build_done(self, result: BuildResult) -> None:
        table = self.query_one("#entries", DataTable)
        table.clear()
        for e in result.entries:
            table.add_row(
                e.term,
                e.category,
                e.affiliation or "-",
                ", ".join(e.aliases[:4]),
            )
        log = self.query_one("#log", Log)
        zip_info = f", {result.zip_path}" if result.zip_path else ""
        log.write_line(
            f"Done ({result.source_tier}, cache_hit={result.cache_hit}, "
            f"{len(result.entries)} entries, {result.alias_count} aliases): "
            f"{result.json_path}, {result.df_path}{zip_info}"
        )
        self._set_build_enabled(True)

    def _set_build_enabled(self, enabled: bool) -> None:
        self.query_one("#build", Button).disabled = not enabled


def main() -> None:
    LoreDictTui().run()


if __name__ == "__main__":
    main()
