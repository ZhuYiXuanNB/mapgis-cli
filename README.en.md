<div align="center">

# 🗺️ mapgis-cli

**A file toolchain for MAPGIS 6.7 — read & write system libraries, points/lines/areas and projects, and render maps without launching MAPGIS.**

<p>
  <a href="README.md"><img src="https://img.shields.io/badge/Language-%E4%B8%AD%E6%96%87-16a34a?style=flat-square" alt="中文"></a>
  <a href="README.en.md"><img src="https://img.shields.io/badge/Language-English-0f172a?style=flat-square" alt="English"></a>
  <a href="https://github.com/ZhuYiXuanNB/mapgis-cli/releases"><img src="https://img.shields.io/badge/Release-v0.1.0-2563eb?style=flat-square" alt="Release"></a>
  <a href="tests/test_cli.py"><img src="https://img.shields.io/badge/Tests-CLI%20selftest-10b981?style=flat-square" alt="CLI self-test"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="License"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/Python-3.9%2B-3776ab?style=flat-square" alt="Python"></a>
  <img src="https://img.shields.io/badge/Platform-Windows-7c3aed?style=flat-square" alt="Windows">
</p>

<p>
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-what-it-does">What it does</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-known-limitations">Limitations</a> ·
  <a href="docs/cli.en.md">Command reference</a>
</p>

<br />

<img src="assets/showcase.jpg" alt="Offline render produced by mapgis-cli" width="78%" />

<sub>Above: a Frieren line-art drawing (DXF → .WL → render). The red hatching is an area pattern, the thin lines are line styles — everything was rendered offline by mapgis-cli, MAPGIS was never started.</sub>

</div>

---

## ✨ Why

MAPGIS 6.7 is old, slow and crashes, but its **geological map style** and **delivery format** (.MPJ + point/line/area files) are still what the industry accepts.
So this tool does exactly one thing:

> **Take the files out of MAPGIS, compute and render them outside, and still deliver a project MAPGIS can reopen and edit.**

- 🔌 **Offline rendering** runs on Python, NumPy, and Pillow. Installation pulls in the Python dependencies;
- 🎯 **Style fidelity** — colour numbers, line styles, patterns and labels are resolved from the system libraries, not approximated away;
- 🔁 **Two-way** — reads .MPJ/.WT/.WL/.WP and writes files MAPGIS opens.

## 🚀 Quick start

~~~powershell
git clone https://github.com/ZhuYiXuanNB/mapgis-cli.git
cd mapgis-cli
powershell -ExecutionPolicy Bypass -File install.ps1
~~~

The installer puts `mapgis` and `mapgis-render` on PATH, sets the user-level `MAPGIS_AUTO_HOME`, and runs the self-test. Run `mapgis selftest` to repeat it. The number of checks depends on the sample files and MAPGIS libraries available locally.

On a Windows machine with MAPGIS 6.7, [revision 9178c27](https://github.com/ZhuYiXuanNB/mapgis-cli/commit/9178c27) passed 45 checks, including a regression test for joining forward and reversed arcs into a polygon boundary. A separate tungsten mapping project verified offline PNG, JPEG and scene JSON export, opening and capturing the native project window, and native JPEG export in 300 DPI RGB and 120 DPI CMYK.

~~~powershell
# 1) System libraries
mapgis lib info "C:\mapgis67\Slib\Pcolor.lib" --json
mapgis lib colors --pcolor "C:\mapgis67\Slib\Pcolor.lib" --limit 12

# 2) Assemble a project from three layers (page size is derived)
mapgis proj make --layers pts.WT lines.WL areas.WP --out demo.MPJ --json

# 3) Render without MAPGIS (offline rasteriser)
mapgis render mpj --mpj demo.MPJ --out demo.jpg --dpi 300 --json

# 4) Point/line/area files only — no project needed
mapgis-render areas.WP -o areas.png

# 5) Hand-over: use MAPGIS' own output module (needs MAPGIS 6.7 installed)
mapgis export jpeg --mpj demo.MPJ --dpi 300 --json
~~~

Everything prints JSON with `--json` (or `MAPGIS_JSON=1`), so it is friendly to scripts and agents.

## 🧭 What it does

| Area | Commands | Notes |
|---|---|---|
| System libraries | `lib info`, `lib colors`, `color scan/check/path` | Pcolor (colour numbers → CMYK/RGB), Subgraph, Linesty, Fillgrph |
| Point/line/area | `wl read/write`, `wp read/write`, `attr read` | Binary readers/writers plus an attribute-table reader |
| Projects | `proj make` | .MPJ assembly, page rectangle, layer records |
| Projects (records) | `proj info/write` | Record-level MPJ read/write; synthetic template, byte-lossless round trip with --template |
| Rendering | `render mpj`, `wl render`, `mapgis-render` | PIL-based rasteriser: areas + patterns, line styles, symbols, labels |
| Scenes | `scene export` | Platform-neutral JSON (v1/v2, gzip, bbox, simplify) for web/mobile viewers |
| MAPGIS driving | `module launch/screenshot`, `export jpeg` | Windows + PowerShell + licensed MAPGIS 6.7; serialised by a session lock |
| Plumbing | `call`, `ledger`, `selftest`, `session` | Tool registry, write ledger, tests, GUI lock |

## 🔬 How it works

- **Formats** are reverse-engineered from MAPGIS 6.7 binaries and validated against real files (byte-level notes in the Chinese `docs/binary-format.md`);
- **Colour** resolves through the `Pcolor.lib` colour table with a fingerprint cache, so a locally edited palette cannot silently break rendering;
- **Rendering** splits into `model` (bytes → shapes) and `paint` (shapes → image), which is also the porting seam for a Dart/WASM mobile renderer;
- **GUI actions** go through the same `TOOL_ARGS` registry the CLI uses, so an MCP server can reuse the signatures later.

## ⚠️ Known limitations

- Pattern tiling scale is close to, but not exactly, the native output;
- Label font weight and the CJK width factor are not fully calibrated;
- `mapgis export jpeg` and `module *` need Windows, PowerShell and a licensed MAPGIS 6.7 (offline rendering does not);
- Native export writes the JPEG next to the project and rejects an existing JPEG with the same name;
- Only one MAPGIS instance can be driven at a time — enforced by a lock file now, so a second call fails fast with `gui_busy` instead of fighting for focus.

## 📄 License

MIT. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

---

<sub>中文说明见 [README.md](README.md)；命令参考见 [docs/cli.en.md](docs/cli.en.md)（中文：[docs/cli.md](docs/cli.md)）。</sub>
