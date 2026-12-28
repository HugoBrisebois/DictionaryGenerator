# Dictionary Generator

Dictionary Generator creates Kobo-compatible custom dictionaries from book
lore. It gathers source context from a MediaWiki site and uses Gemini to
compile dictionary entries in a Kobo-readable `.df` format.

## Screenshots

<img width="1920" height="950" alt="Screenshot From 2026-12-28 13-25-53" src="https://github.com/user-attachments/assets/06204efd-ad74-4c81-916a-71f3ea8a17cb" />
<img width="1920" height="950" alt="Screenshot From 2026-12-28 13-39-27" src="https://github.com/user-attachments/assets/37cd1879-96d8-4a43-98a9-db1a71770f7a" />


## Download the AppImage

The easiest way to use Dictionary Generator on Linux is to download the
`DictionaryGenerator-x86_64.AppImage` release asset.

```bash
chmod +x DictionaryGenerator-x86_64.AppImage
./DictionaryGenerator-x86_64.AppImage --tui
``` README is the first 

The AppImage includes its own Kobo-compatible `dictgen` binary, so no separate
dictgen installation is required.

To view command-line options:

```bash
./DictionaryGenerator-x86_64.AppImage --help
```

## Requirements

### For the AppImage

- Linux x86-64
- A Gemini API key
- Internet access for MediaWiki and Gemini

### For source use

- Python 3.10 or newer
- A Gemini API key
- Internet access for MediaWiki and Gemini

## Configure Gemini

Create or verify a Gemini API key in Google AI Studio. Export it in the
terminal that starts Dictionary Generator:

```bash
export GEMINI_API_KEY="your-api-key"
```

Do not commit API keys to this repository or include them in the AppImage.

You can optionally select different Gemini models:

```bash
export GEMINI_RESEARCH_MODEL="gemini-model-name"
export GEMINI_COMPILE_MODEL="gemini-model-name"
```

## Run the interactive interface

The terminal interface lets you enter the title, author, spoiler cutoff,
focus terms, and MediaWiki URL.

From source:

```bash
.venv/bin/python src/main.py --tui
```

From the AppImage:

```bash
./DictionaryGenerator-x86_64.AppImage --tui
```

Press `Ctrl+B` or select **Build Dictionary** to start a build.

## Run from the command line

From source:

```bash
.venv/bin/python src/main.py \
  --title "The Hobbit" \
  --author "J.R.R. Tolkien"
```

From the AppImage:

```bash
./DictionaryGenerator-x86_64.AppImage \
  --title "The Hobbit" \
  --author "J.R.R. Tolkien"
```

### Useful options

```text
--title          Book or series title
--author         Author name
--cutoff         Optional spoiler cutoff, for example "Book 1 Chapter 12"
--terms          Comma-separated terms to prioritize
--terms-file     File containing one priority term per line
--max-chunks     Maximum number of Gemini compilation chunks
--wiki-url       MediaWiki api.php URL
--out-dir        Output directory
--db             SQLite cache file
--refresh        Ignore cached lore
--skip-dictgen   Stop after creating JSON and .df files
--dictgen-bin    Use a specific Kobo-compatible dictgen binary
```

Example with more control:

```bash
.venv/bin/python src/main.py \
  --title "Dune" \
  --author "Frank Herbert" \
  --cutoff "Dune" \
  --terms "House Atreides, Arrakis, Bene Gesserit" \
  --wiki-url "https://dune.fandom.com/api.php" \
  --out-dir build
```

## MediaWiki presets

The TUI includes presets for:

- English Wikipedia
- Dune Fandom
- A Wiki of Ice and Fire

You can also provide another MediaWiki `api.php` URL with `--wiki-url`.

## Generated files

Build artifacts are written to `build/` by default:

| File | Purpose |
| --- | --- |
| `*_entries.json` | Structured source and compiled entry data |
| `*.df` | Kobo dictionary source format |
| `dicthtml-*.zip` | Kobo-compatible compiled dictionary |

The SQLite cache is stored in `lore_cache.sqlite` by default. Use `--refresh`
to bypass cached entries.

## Install on a Kobo

1. Connect the Kobo with a USB cable.
2. Open the Kobo storage device.
3. Copy `build/dicthtml-*.zip` to `.adds/dict/`.
4. Safely eject the Kobo.
5. Restart or reconnect the Kobo.
6. Open a book and use the in-book lookup menu to find the dictionary.

The exact mount or storage location depends on your operating system and Kobo
model.

## Install from source

Clone the repository and create a virtual environment:

```bash
git clone https://github.com/HugoBrisebois/DictionaryGenerator.git
cd DictionaryGenerator
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Install the Kobo-compatible `dictgen v0.3.2` binary:

```bash
curl -fL \
  https://github.com/pgaskin/dictutil/releases/download/v0.3.2/dictgen-linux-64bit \
  -o .venv/bin/dictgen-kobo
chmod 755 .venv/bin/dictgen-kobo
```

The source project automatically uses `.venv/bin/dictgen-kobo`.

To use another binary:

```bash
export DICTGEN_BIN="/path/to/dictgen-kobo"
```

Or pass `--dictgen-bin "/path/to/dictgen-kobo"`.

## Build an AppImage locally

This process creates the application bundle, then places it inside an AppDir
and packages the AppDir with AppImageKit.

Install PyInstaller in the project environment:

```bash
.venv/bin/python -m pip install pyinstaller
```

Build the PyInstaller bundle:

```bash
.venv/bin/pyinstaller \
  --noconfirm \
  --clean \
  --onedir \
  --console \
  --name DictionaryGenerator \
  --paths src \
  --add-binary '.venv/bin/dictgen-kobo:bin' \
  --collect-all textual \
  --collect-all google.genai \
  --collect-all pydantic \
  src/main.py
```

Create the AppDir and copy the bundle:

```bash
mkdir -p dist/AppDir/usr/bin
cp -a dist/DictionaryGenerator dist/AppDir/usr/bin/DictionaryGenerator
```

Create `dist/AppDir/AppRun`:

```bash
cat > dist/AppDir/AppRun <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export DICTGEN_BIN="$HERE/usr/bin/DictionaryGenerator/_internal/bin/dictgen-kobo"
exec "$HERE/usr/bin/DictionaryGenerator/DictionaryGenerator" "$@"
EOF
chmod 755 dist/AppDir/AppRun
```

Create the desktop entry and icon:

```bash
cat > dist/AppDir/DictionaryGenerator.desktop <<'EOF'
[Desktop Entry]
Name=Dictionary Generator
Comment=Build Kobo lore dictionaries
Exec=DictionaryGenerator --tui
Icon=dictionarygenerator
Type=Application
Categories=Utility;
Terminal=true
EOF

cat > dist/AppDir/dictionarygenerator.svg <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <rect x="24" y="24" width="208" height="208" rx="28" fill="#3f51b5"/>
  <path d="M72 68h112v20H72zm0 48h112v20H72zm0 48h76v20H72z" fill="#fff"/>
</svg>
EOF
```

Download `appimagetool` and build the final image:

```bash
curl -fL \
  -o appimagetool-x86_64.AppImage \
  https://github.com/AppImage/AppImageKit/releases/download/13/obsolete-appimagetool-x86_64.AppImage
chmod 755 appimagetool-x86_64.AppImage
APPIMAGE_EXTRACT_AND_RUN=1 \
  ./appimagetool-x86_64.AppImage \
  dist/AppDir \
  dist/DictionaryGenerator-x86_64.AppImage
```

## Troubleshooting

### `GEMINI_API_KEY is not set`

Set `GEMINI_API_KEY` in the terminal before opening Dictionary Generator.

### The Wiki is thin or missing

Dictionary Generator may fall back to Gemini Google Search grounding when it
cannot collect enough MediaWiki context. An API key is still required.

### HTTP 403 from MediaWiki

Check that `--wiki-url` points to a MediaWiki `api.php` endpoint and that the
site allows automated API access.

### `dictgen` is not found or is invalid

Use the Kobo-compatible dictutil binary from this project. The unrelated
`dictgen` package supplied by systems such as zxcvbn-c is not supported.

