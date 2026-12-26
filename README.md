# ModSwitch

**A lightweight, zero-dependency, dark-themed PC mod manager in a single Python file.**

Switch loose-file mods on and off, back up originals automatically, and restore your game to stock with one click.

![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Zero Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-brightgreen)
[![tests](https://github.com/HariMurali11/ModSwitch/actions/workflows/tests.yml/badge.svg)](https://github.com/HariMurali11/ModSwitch/actions/workflows/tests.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

![ModSwitch demo](docs/demo.gif)

![ModSwitch window](docs/screenshot.png)

## Features
- **ROM hack patching:** applies `.ips`, `.bps`, `.ups`, `.ppf` and (with xdelta3 installed) `.xdelta` patches to a ROM with the same file name, and restores the original afterwards
- **Cheat and shader files:** sorts `.cht` into `cheats/` and shader presets into `shaders/`; your emulator loads them
- **Multi-launcher auto-detection:** Steam, Epic Games, GOG Galaxy, Xbox / Game Pass, EA App / Origin, Ubisoft Connect, and Battle.net
- **Popular games browser:** Live search across **40+ popular moddable games** with default install folders pre-filled
- **Archive support:** `.zip` natively, plus `.7z` and `.rar` via 7-Zip, UnRAR, or Windows `bsdtar`
- **Basic FOMOD support:** Pick optional files; conditional steps and required-file rules are not handled
- **Bethesda `plugins.txt` sync:** Automatically enables `.esp` / `.esm` / `.esl` plugins while keeping your existing entries intact
- **Archive routing hints:** Auto-routes Unreal `.pak` mods to `Content/Paks/~mods` and Source `.vpk` mods to `custom`
- **Safe backups & clean restore:** Backs up overwritten files, tracks newly created directories, and restores cleanly in one click
- **Load order:** Mods lower in the list win
- **Zero extra Python packages:** Pure Python standard library + Tkinter

## Quick Start
**Windows .exe (no Python needed):** download `ModSwitch.exe` from [Releases](https://github.com/HariMurali11/ModSwitch/releases), put it in its own folder (not Program Files) and run it. It saves data beside itself. It is unsigned, so Windows may warn you.

**From source:** `git clone https://github.com/HariMurali11/ModSwitch.git`
1. Install [Python 3.9+](https://www.python.org/downloads/) (keep **tcl/tk** selected).
2. Download or clone this repository.
3. Double-click `run.bat` (or run `python mod_manager.py`).
4. Click **Find my games** (or **Popular games**) → **Add mod…** → **On / Off** → **Apply to game**.

## Adding Custom Games
See [docs/HOW_TO_ADD_GAMES.md](docs/HOW_TO_ADD_GAMES.md) for adding any other game or creating a `custom_games.json` preset.

## Safety & Scope
- Back up your saves before modding, and click **Restore original** before updating a game.
- Do **not** use on online/anti-cheat protected games.
- True binary-in-place editing inside existing `.bsa`/`.ba2`/`.assets`/`.bundle` archives still requires game-specific external patchers.

To build the .exe yourself, run `build_exe.bat`.

## Tests
```bash
python -m unittest discover tests -v
```

Not affiliated with any game publisher or other mod manager. MIT licensed.
