from __future__ import annotations

from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgts import (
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
    CSS = """
    Scree { layout: horizontal; }
    #sidebar { width: 44; padding: 1 2; border-right: solid $primary; }
    # #main { padding: 1 2; }
    # #entries { height: 1fr; }
    # #log { height: 12; border-top: solid $secondary; }
    # Input, button, Checkbox { margin-bottom: 1; }
    """

    def compose(self) -> composeReasult:
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Label("Book & spoiler Cutoff")
                yield Input(id="title", placeholder="Title (e.g. Dune)")
                yield Input(id="author", placeholder="Author (e.g. Frank Herbert)")
                yield Input(id="cutoff", placeholder="Spoiler cutoff (optional")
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
                yield Input(id="chunks", value="4", placeholder="Max chunks (1-8")
                yield Checkbox("Refresh cache (--refresh)", id="refresh")
                yield Checkbox("Skip dictgen (--skip-dictgen)", id="skip_dictgen")
                yield Button("Build Dictionary", id="build", variant="primary")
            with Vertical(id="main"):
                yield DataTable(id="entries")
                yield Log(id="log", highlight=True)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#entires", DataTable)
        table.add_column("Term", "Category", "Affiliation", "Aliases")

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
        pass
