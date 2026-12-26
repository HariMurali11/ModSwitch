"""ModSwitch for loose-file PC mods. Needs Python 3.9+ (standard library only). Run: python mod_manager.py"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile, zlib, configparser
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

# A packaged .exe unpacks to a temporary folder, so keep data beside the .exe instead.
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
ROOT = APP_DIR / "manager_data"
MODS, BACKUP = ROOT / "mods", ROOT / "backup"
STATE = ROOT / "state.json"
CONFIG = {}
GAME = Path()
KEEP = {"natives", "reframework", "data", "bepinex", "mods", "~mods", "custom"}
# Folders that are mod content, never a packaging wrapper.
CONTENT = {"textures", "meshes", "scripts", "sound", "music", "interface", "strings", "materials", "video",
           "seq", "mcm", "skse", "f4se", "sfse", "obse", "nvse", "plugins", "patchers", "config", "content",
           "paks", "models", "maps", "cfg"}
SKIP = {"modinfo.ini", "screenshot.jpg", "screenshot.png", "readme.txt"}
PLUGIN_EXTS = {".esp", ".esm", ".esl"}
ARCHIVE_EXTS = {".pak", ".vpk", ".bsa", ".ba2", ".assets", ".bundle"}
PATCH_EXTS = {".ips", ".bps", ".ups", ".xdelta", ".ppf", ".cht", ".glslp", ".slangp"}


def load():
    if STATE.exists():
        data = json.loads(STATE.read_text(encoding="utf-8"))
        if "games" not in data:  # keep the setup from the earlier version
            data = {"current": "My game", "games": {"My game": {**data, "dir": "."}}}
    else:
        data = {"current": "My game", "games": {"My game": new_profile("1")}}
    CONFIG.update(data)


def new_profile(number):
    return {"game": "", "mods": [], "installed": {}, "dir": "games/" + number}


def use(name):
    """Switch to a game profile; each has its own mods and backups."""
    global MODS, BACKUP, GAME
    CONFIG["current"] = name
    profile = CONFIG["games"][name]
    MODS, BACKUP = ROOT / profile["dir"] / "mods", ROOT / profile["dir"] / "backup"
    MODS.mkdir(parents=True, exist_ok=True)
    GAME = Path(profile["game"])
    return profile


def save(state=None):
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(CONFIG, indent=2), encoding="utf-8")
    tmp.replace(STATE)


# Default install folder for popular moddable games: name -> (subfolder, keep the mod's own folder)
PRESETS = {
    "The Elder Scrolls V: Skyrim": ("Data", False),
    "The Elder Scrolls V: Skyrim Special Edition": ("Data", False),
    "The Elder Scrolls IV: Oblivion": ("Data", False),
    "The Elder Scrolls III: Morrowind": ("Data Files", False),
    "Fallout 3": ("Data", False),
    "Fallout: New Vegas": ("Data", False),
    "Fallout 4": ("Data", False),
    "Starfield": ("Data", False),
    "Cyberpunk 2077": ("", False),
    "The Witcher 3: Wild Hunt": ("mods", True),
    "Elden Ring": ("Game", False),
    "Sekiro: Shadows Die Twice": ("mods", False),
    "Dark Souls III": ("Game", False),
    "Stardew Valley": ("Mods", True),
    "RimWorld": ("Mods", True),
    "Valheim": ("BepInEx/plugins", True),
    "Lethal Company": ("BepInEx/plugins", True),
    "Hollow Knight": ("hollow_knight_Data/Managed/Mods", True),
    "Subnautica": ("BepInEx/plugins", True),
    "Risk of Rain 2": ("BepInEx/plugins", True),
    "Terraria": ("Mods", True),
    "Slay the Spire": ("mods", True),
    "Resident Evil 2": ("", False),
    "Resident Evil 4": ("", False),
    "Monster Hunter: World": ("nativePC", False),
    "Monster Hunter Rise": ("", False),
    "Red Dead Redemption 2": ("", False),
    "Grand Theft Auto V": ("mods", False),
    "Left 4 Dead 2": ("left4dead2/addons", False),
    "Team Fortress 2": ("tf/custom", True),
    "Garry's Mod": ("garrysmod/addons", True),
    "Half-Life 2": ("hl2/custom", True),
    "Palworld": ("Pal/Content/Paks/~mods", False),
    "Hogwarts Legacy": ("Phoenix/Content/Paks/~mods", False),
    "S.T.A.L.K.E.R. 2": ("Stalker2/Content/Paks/~mods", False),
    "Mount & Blade II: Bannerlord": ("Modules", True),
    "Emulator / ROM hacks": ("", False),
}


def preset(name):
    """Built-in presets, overridden by the person's own custom_games.json."""
    table = {k.lower(): {"into": v[0], "keep": v[1]} for k, v in PRESETS.items()}
    custom = APP_DIR / "custom_games.json"
    if custom.exists():
        try:
            for entry in json.loads(custom.read_text(encoding="utf-8-sig")):
                table[entry["name"].lower()] = entry
        except (ValueError, KeyError, TypeError):
            print("custom_games.json has a mistake and was ignored.")
    plain = re.sub("[\u2122\u00ae]", "", name).strip().lower()
    return table.get(plain, {})


def steam_roots():
    roots = [Path("C:/Program Files (x86)/Steam"), Path.home() / ".steam/steam"]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    return roots


def popular_games(query=""):
    """Return all built-in + custom game presets matching query."""
    table = {k: {"into": v[0], "keep": v[1]} for k, v in PRESETS.items()}
    custom = APP_DIR / "custom_games.json"
    if custom.exists():
        try:
            for entry in json.loads(custom.read_text(encoding="utf-8-sig")):
                table[entry["name"]] = {"into": entry.get("into", ""), "keep": entry.get("keep", False)}
        except (ValueError, KeyError, TypeError):
            pass
    q = query.strip().lower()
    return {k: v for k, v in sorted(table.items(), key=lambda kv: kv[0].lower()) if not q or q in k.lower()}


def _scan_registry_games(hive_path, path_value, name_value=None):
    """Read installed games from a Windows registry key containing subkeys."""
    found = {}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, hive_path) as root:
            i = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(root, i)
                    i += 1
                except OSError:
                    break
                try:
                    with winreg.OpenKey(root, sub_name) as sub:
                        install_dir = winreg.QueryValueEx(sub, path_value)[0]
                        if not install_dir or not Path(install_dir).is_dir():
                            continue
                        if name_value:
                            display = winreg.QueryValueEx(sub, name_value)[0]
                        else:
                            display = Path(install_dir).name
                        if display:
                            found[str(display)] = str(Path(install_dir))
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    return found


def find_games(
    roots=None,
    epic=Path("C:/ProgramData/Epic/EpicGamesLauncher/Data/Manifests"),
    extra_roots=None,
):
    """Installed Steam, Epic, GOG, Xbox/Game Pass, EA, Ubisoft, and Battle.net games as {name: folder}."""
    found, libraries = {}, set()
    for root in roots or steam_roots():
        libraries.add(root)
        vdf = root / "steamapps/libraryfolders.vdf"
        if vdf.exists():
            for path in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace")):
                libraries.add(Path(path.replace("\\\\", "\\")))
    for library in libraries:
        for manifest in (library / "steamapps").glob("appmanifest_*.acf"):
            text = manifest.read_text(encoding="utf-8", errors="replace")
            name = re.search(r'"name"\s+"([^"]+)"', text)
            folder = re.search(r'"installdir"\s+"([^"]+)"', text)
            if name and folder:
                path = library / "steamapps/common" / folder[1]
                if path.is_dir():
                    found[name[1]] = str(path)
    for item in epic.glob("*.item"):
        try:
            data = json.loads(item.read_text(encoding="utf-8-sig"))
            if Path(data["InstallLocation"]).is_dir():
                found[data["DisplayName"]] = data["InstallLocation"]
        except (OSError, ValueError, KeyError):
            pass

    if roots is None:
        # GOG Galaxy registry
        found.update(_scan_registry_games(r"SOFTWARE\WOW6432Node\GOG.com\Games", "path", "gameName"))
        found.update(_scan_registry_games(r"SOFTWARE\GOG.com\Games", "path", "gameName"))
        # Ubisoft Connect registry
        found.update(_scan_registry_games(r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs", "InstallDir"))
        # Common folder-based launchers: Xbox/Game Pass, EA App, Origin, GOG Galaxy, Battle.net
        default_extra = [
            Path("C:/XboxGames"),
            Path("C:/Program Files/EA Games"),
            Path("C:/Program Files (x86)/Origin Games"),
            Path("C:/Program Files (x86)/GOG Galaxy/Games"),
            Path("C:/Program Files (x86)/Battle.net"),
        ]
    else:
        default_extra = []

    for base in (extra_roots if extra_roots is not None else default_extra):
        if base.is_dir():
            for child in base.iterdir():
                if child.is_dir() and child.name not in found:
                    # Xbox/Game Pass games often nest the real folder under Content/
                    content = child / "Content"
                    found[child.name] = str(content if content.is_dir() else child)
    return found


def _find_extractor(suffix):
    """Find an installed CLI extractor for .7z or .rar archives."""
    candidates = []
    if suffix == ".7z":
        candidates = [
            shutil.which("7z"),
            shutil.which("7za"),
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            shutil.which("tar"),
        ]
    elif suffix == ".rar":
        candidates = [
            shutil.which("unrar"),
            shutil.which("7z"),
            r"C:\Program Files\WinRAR\UnRAR.exe",
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            shutil.which("tar"),
        ]
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    return None


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_move_extracted(staging, dest):
    """Move extracted files from staging into dest after checking for path escapes or symlinks."""
    base = staging.resolve()
    for p in staging.rglob("*"):
        if p.is_symlink() or not p.resolve().is_relative_to(base):
            raise ValueError(f"Unsafe path or symlink inside archive: {p.name}")
    dest.mkdir(parents=True, exist_ok=True)
    for item in staging.iterdir():
        shutil.move(str(item), str(dest / item.name))


def extract_archive(path, dest):
    """Extract .zip natively; extract .7z/.rar via 7-Zip, UnRAR, or bsdtar if available."""
    archive = Path(path)
    suffix = archive.suffix.lower()
    if suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                p = PurePosixPath(member.replace("\\", "/"))
                if p.is_absolute() or ".." in p.parts or ":" in member:
                    raise ValueError("Unsafe file path inside zip")
            z.extractall(dest)
        return
    if suffix not in {".7z", ".rar"}:
        raise ValueError(f"Unsupported archive format: {suffix}")
    tool = _find_extractor(suffix)
    if not tool:
        raise RuntimeError(
            f"Extracting {suffix} requires 7-Zip, WinRAR (UnRAR), or bsdtar on your system."
        )
    exe = Path(tool).name.lower()
    with tempfile.TemporaryDirectory(prefix="modswitch_extract_") as tmp:
        staging = Path(tmp)
        if "unrar" in exe:
            cmd = [tool, "x", "-y", str(archive), str(staging) + os.sep]
        elif "tar" in exe:
            cmd = [tool, "-xf", str(archive), "-C", str(staging)]
        else:
            cmd = [tool, "x", "-y", f"-o{staging}", str(archive)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or res.stdout.strip() or f"{exe} failed.")
        _safe_move_extracted(staging, dest)


def find_fomod_config(folder):
    """Return path to fomod/ModuleConfig.xml if present (case-insensitive)."""
    for p in folder.rglob("*"):
        if p.is_file() and p.name.lower() == "moduleconfig.xml" and p.parent.name.lower() == "fomod":
            return p
    return None


def parse_fomod(xml_path):
    """Parse a FOMOD ModuleConfig.xml into a simple list of steps -> groups -> options."""
    tree = ET.parse(xml_path)
    root = tree.getroot()
    module_name = (root.findtext("moduleName") or xml_path.parent.parent.name).strip()
    steps = []
    for step in root.findall("./installSteps/installStep"):
        groups = []
        for group in step.findall("./optionalFileGroups/group"):
            options = []
            for plugin in group.findall("./plugins/plugin"):
                files = []
                files_el = plugin.find("files")
                if files_el is not None:
                    for item in files_el:
                        src = item.get("source", "")
                        dst = item.get("destination", src)
                        if src:
                            files.append((item.tag.lower(), src, dst))
                options.append({
                    "name": plugin.get("name", "Option"),
                    "description": (plugin.findtext("description") or "").strip(),
                    "files": files,
                })
            if options:
                groups.append({
                    "name": group.get("name", "Options"),
                    "type": group.get("type", "SelectAny"),
                    "options": options,
                })
        if groups:
            steps.append({"name": step.get("name", "Install Step"), "groups": groups})
    return {"name": module_name, "steps": steps}


def detect_plugins_file(game_name, game_path):
    """Locate Bethesda plugins.txt in %LOCALAPPDATA% for Skyrim/Fallout/Starfield."""
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    mapping = {
        "skyrim special edition": "Skyrim Special Edition",
        "skyrim": "Skyrim",
        "oblivion": "Oblivion",
        "fallout 4": "Fallout4",
        "fallout 3": "Fallout3",
        "fallout: new vegas": "FalloutNV",
        "starfield": "Starfield",
    }
    plain = re.sub("[\u2122\u00ae]", "", game_name).strip().lower()
    folder = next((v for k, v in mapping.items() if plain.endswith(k)), None)
    if folder:
        candidate = local / folder / "plugins.txt"
        if candidate.parent.exists():
            return candidate
    if game_path and (Path(game_path) / "Data").is_dir() and folder:
        return local / folder / "plugins.txt"
    return None


def sync_plugins_txt(plugins_file, installed_rels, use_asterisk=True):
    """Enable/add .esp/.esm/.esl plugins in plugins.txt without losing user entries or raw bytes."""
    plugins = []
    seen = set()
    for rel in installed_rels:
        p = Path(rel)
        if p.suffix.lower() in PLUGIN_EXTS:
            key = p.name.lower()
            if key not in seen:
                seen.add(key)
                plugins.append(p.name)
    if not plugins:
        return {}
    want = {name.lower() for name in plugins}
    plugins_file = Path(plugins_file)
    plugins_file.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    existing = set()
    enabled_existing = []
    added = []
    if plugins_file.exists():
        raw_lines = plugins_file.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
        for line in raw_lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                bare = stripped.lstrip("*")
                low = bare.lower()
                existing.add(low)
                if use_asterisk and low in want and not stripped.startswith("*"):
                    lead = line[:len(line) - len(line.lstrip())]
                    lines.append(f"{lead}*{line.lstrip()}")
                    enabled_existing.append(bare)
                    continue
            lines.append(line)
    prefix = "*" if use_asterisk else ""
    for name in plugins:
        if name.lower() not in existing:
            lines.append(f"{prefix}{name}")
            existing.add(name.lower())
            added.append(name)
    if added or enabled_existing:
        plugins_file.write_text("\n".join(lines) + "\n", encoding="utf-8", errors="surrogateescape")
        return {"added": added, "enabled": enabled_existing}
    return {}


def archive_routing_hint(game_path, rel):
    """Return a hint or suggested subfolder for archive-based mods (.pak/.vpk/.bsa/.ba2/Unity)."""
    ext = Path(rel).suffix.lower()
    if ext not in ARCHIVE_EXTS:
        return None
    game = Path(game_path)
    if ext == ".pak":
        paks = list(game.glob("**/Content/Paks"))
        if paks:
            return str((paks[0] / "~mods").relative_to(game).as_posix())
    if ext == ".vpk":
        custom = list(game.glob("*/custom"))
        if custom:
            return str(custom[0].relative_to(game).as_posix())
    return None


def apply_ips_patch(rom_bytes, patch_bytes):
    """Apply a standard IPS ROM hack patch in pure Python and return the patched bytes."""
    if not patch_bytes.startswith(b"PATCH"):
        raise ValueError("Invalid IPS patch header.")
    out = bytearray(rom_bytes)
    pos = 5
    while pos + 3 <= len(patch_bytes):
        if patch_bytes[pos:pos + 3] == b"EOF":
            return bytes(out)
        offset = int.from_bytes(patch_bytes[pos:pos + 3], "big")
        pos += 3
        size = int.from_bytes(patch_bytes[pos:pos + 2], "big")
        pos += 2
        if size == 0:
            rle_size = int.from_bytes(patch_bytes[pos:pos + 2], "big")
            pos += 2
            value = patch_bytes[pos:pos + 1] * rle_size
            pos += 1
        else:
            value = patch_bytes[pos:pos + size]
            pos += size
        end = offset + len(value)
        if end > len(out):
            out.extend(b"\x00" * (end - len(out)))
        out[offset:end] = value
    raise ValueError("IPS patch missing EOF marker.")


PATCHERS = {".ips", ".bps", ".ups", ".ppf", ".xdelta"}
ROM_EXTS = {".nes", ".fds", ".sfc", ".smc", ".swc", ".fig", ".gb", ".gbc", ".gba", ".nds", ".n64", ".z64",
            ".v64", ".md", ".gen", ".32x", ".sms", ".gg", ".pce", ".a26", ".a78", ".lnx", ".ngp", ".ws",
            ".wsc", ".bin", ".iso", ".img"}


def _number(data, pos):
    """Read the variable-length number used by BPS and UPS."""
    value, shift = 0, 1
    while True:
        byte = data[pos]
        pos += 1
        value += (byte & 0x7F) * shift
        if byte & 0x80:
            return value, pos
        shift <<= 7
        value += shift


def _check(data, stored, what):
    if zlib.crc32(data) != int.from_bytes(stored, "little"):
        raise ValueError(what + " checksum mismatch: wrong game version or damaged patch")


def apply_bps_patch(rom, patch):
    if patch[:4] != b"BPS1":
        raise ValueError("Invalid BPS patch header")
    _check(patch[:-4], patch[-4:], "Patch")
    _check(rom, patch[-12:-8], "ROM")
    _, pos = _number(patch, 4)
    size, pos = _number(patch, pos)
    meta, pos = _number(patch, pos)
    pos += meta
    out, source_at, target_at = bytearray(), 0, 0
    while pos < len(patch) - 12:
        action, pos = _number(patch, pos)
        kind, length = action & 3, (action >> 2) + 1
        if len(out) + length > size:
            raise ValueError("Damaged BPS patch")
        if kind == 0:
            out += rom[len(out):len(out) + length]
        elif kind == 1:
            out += patch[pos:pos + length]
            pos += length
        else:
            move, pos = _number(patch, pos)
            move = -(move >> 1) if move & 1 else move >> 1
            if kind == 2:
                source_at += move
                out += rom[source_at:source_at + length]
                source_at += length
            else:
                target_at += move
                for _ in range(length):  # may overlap, so one byte at a time
                    out.append(out[target_at])
                    target_at += 1
    _check(out, patch[-8:-4], "Result")
    return bytes(out)


def apply_ups_patch(rom, patch):
    if patch[:4] != b"UPS1":
        raise ValueError("Invalid UPS patch header")
    _check(patch[:-4], patch[-4:], "Patch")
    _check(rom, patch[-12:-8], "ROM")
    _, pos = _number(patch, 4)
    size, pos = _number(patch, pos)
    out, at = bytearray(rom), 0
    out.extend(bytes(max(0, size - len(out))))
    while pos < len(patch) - 12:
        skip, pos = _number(patch, pos)
        at += skip
        while patch[pos]:
            if at < len(out):
                out[at] ^= patch[pos]
            at, pos = at + 1, pos + 1
        at, pos = at + 1, pos + 1
    del out[size:]
    _check(out, patch[-8:-4], "Result")
    return bytes(out)


def apply_ppf_patch(rom, patch):
    version = {b"PPF10": 1, b"PPF20": 2, b"PPF30": 3}.get(patch[:5])
    if not version:
        raise ValueError("Invalid PPF patch header")
    end = patch.find(b"@BEGIN_FILE_ID.DIZ")
    end = len(patch) if end < 0 else end
    pos, width, undo = 56, 4, False
    if version == 2:
        pos = 1084
    elif version == 3:
        width, undo = 8, bool(patch[58])
        pos = 1084 if patch[57] else 60
    out = bytearray(rom)
    while pos + width < end:
        at = int.from_bytes(patch[pos:pos + width], "little")
        length = patch[pos + width]
        pos += width + 1
        if at + length > len(out):
            raise ValueError("PPF patch does not fit this disc image")
        out[at:at + length] = patch[pos:pos + length]
        pos += length * (2 if undo else 1)
    return bytes(out)


def apply_xdelta_patch(rom, patch):
    tool = shutil.which("xdelta3") or shutil.which("xdelta")
    if not tool:
        raise ValueError(".xdelta patches need the free xdelta3 program on your PATH")
    with tempfile.TemporaryDirectory() as tmp:
        old, delta, new = (Path(tmp) / n for n in ("old", "delta", "new"))
        old.write_bytes(rom)
        delta.write_bytes(patch)
        run = subprocess.run([tool, "-d", "-s", str(old), str(delta), str(new)], capture_output=True)
        if run.returncode != 0:
            raise ValueError("xdelta failed: wrong game version or damaged patch")
        return new.read_bytes()


def find_rom(game, patch_name):
    """The ROM a patch belongs to has the same file name, e.g. Game.sfc and Game.bps."""
    stem = Path(patch_name).stem.lower()
    return [p.relative_to(game) for p in game.rglob("*")
            if p.suffix.lower() in ROM_EXTS and p.stem.lower() == stem and p.is_file()]


def plan_files(state, game):
    """Work out every file to write, before anything in the game changes."""
    plan = {}
    for mod in state["mods"]:
        if not mod["on"]:
            continue
        files = list(mod_files(mod))
        shader = any(r.suffix.lower() in {".slangp", ".glslp"} for r, _ in files)
        for rel, source in files:
            kind = rel.suffix.lower()
            if kind in PATCHERS:
                roms = find_rom(game, rel.name)
                if len(roms) > 1:
                    raise ValueError(f"Several ROMs match {rel.name}. Keep only one with that name.")
                if roms:
                    key = roms[0].as_posix().lower()
                    data = plan[key][1] if key in plan else game / roms[0]
                    data = data if isinstance(data, bytes) else data.read_bytes()
                    patcher = {".ips": apply_ips_patch, ".bps": apply_bps_patch, ".ups": apply_ups_patch,
                               ".ppf": apply_ppf_patch, ".xdelta": apply_xdelta_patch}[kind]
                    plan[key] = (roms[0], patcher(data, source.read_bytes()))
                    continue
                if kind != ".xdelta":  # some PC games ship .xdelta files to copy as they are
                    raise ValueError(f"No ROM named like {rel.name}. Rename the patch to match your ROM.")
            if not mod.get("into"):
                folders = {p.lower() for p in rel.parts[:-1]}
                if shader and "shaders" not in folders:
                    rel = Path("shaders") / rel
                elif kind == ".cht" and "cheats" not in folders:
                    rel = Path("cheats") / rel
                hint = archive_routing_hint(game, rel)
                if hint and len(rel.parts) == 1:
                    rel = Path(hint) / rel.name
            plan[rel.as_posix().lower()] = (rel, source)
    return plan


def mod_root(folder, into=""):
    """Skip wrapper folders: find the level holding modinfo.ini or natives/."""
    while True:
        items = list(folder.iterdir())
        names = {i.name.lower() for i in items}
        if "modinfo.ini" in names or len(items) != 1 or not items[0].is_dir():
            return folder
        # A folder the game already has is part of the mod, not a wrapper.
        name = items[0].name
        if name.lower() in KEEP | CONTENT:
            return folder
        if GAME.is_absolute() and ((GAME / name).is_dir() or (GAME / into / name).is_dir()):
            return folder
        folder = items[0]


def mod_info(name):
    ini = mod_root(MODS / name) / "modinfo.ini"
    info = {"name": name, "version": "", "author": "", "description": ""}
    if ini.exists():
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string("[m]\n" + ini.read_text(encoding="utf-8-sig", errors="replace"))
            info.update({k: v for k, v in parser["m"].items() if k in info and v})
        except configparser.Error:
            pass
    return info


def mod_files(mod):
    base = MODS / mod["name"]
    into = mod.get("into", "")
    if mod.get("keep"):
        root = base
        items = list(base.iterdir())
        already_wrapped = len(items) == 1 and items[0].is_dir()
        if not already_wrapped:
            into = f"{into}/{mod['name']}" if into else mod["name"]
    else:
        root = mod_root(base, into)
    if into:
        top = into.split("/")[0].lower()
        if any(i.is_dir() and i.name.lower() == top for i in root.iterdir()):
            into = ""  # the zip already contains that folder
    for f in root.rglob("*"):
        if f.is_file() and not (f.parent == root and f.name.lower() in SKIP):
            yield Path(into) / f.relative_to(root), f


def _remove_created_dirs(state, game):
    """Remove empty directories that ModSwitch created during apply."""
    dirs = state.pop("created_dirs", [])
    for rel in sorted(dirs, key=lambda p: len(PurePosixPath(p).parts), reverse=True):
        d = game / rel
        if d.exists():
            try:
                d.rmdir()
            except OSError:
                pass


def _remove_plugin_lines(state):
    added = state.pop("plugins_added", None)
    if not added or not Path(added["file"]).exists():
        return
    path = Path(added["file"])
    remove_names = {n.lower() for n in added.get("names", [])}
    disable_names = {n.lower() for n in added.get("enabled", [])}
    lines = path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
    kept = []
    for line in lines:
        stripped = line.strip()
        bare_low = stripped.lstrip("*").lower()
        if bare_low in remove_names:
            continue
        if bare_low in disable_names and stripped.startswith("*"):
            lead = line[:len(line) - len(line.lstrip())]
            kept.append(lead + line.lstrip()[1:])
            continue
        kept.append(line)
    path.write_text("".join(l + "\n" for l in kept), encoding="utf-8", errors="surrogateescape")


def _is_changed(game, entry):
    """True if the file differs from both what was installed and the original."""
    target, expected = game / entry["rel"], entry.get("sha256")
    if not expected or not target.is_file():
        return False
    actual = _file_sha256(target)
    if actual == expected:
        return False
    backup = BACKUP / entry["rel"]
    return not (entry["original"] and backup.is_file() and _file_sha256(backup) == actual)


def changed_files(state):
    """Installed files that something else has edited since Apply."""
    game = Path(state["game"])
    return [e["rel"] for e in state["installed"].values() if _is_changed(game, e)]


def _aside_dir():
    """A new folder for copies that would otherwise be overwritten."""
    return BACKUP.parent / "changed" / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}"


def _set_aside(source, folder, rel):
    (folder / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, folder / rel)


def restore_all(state, changed=None):
    """Return the game folder to how it was before any mods.

    Files edited since apply are left alone and stay tracked, unless changed is
    "restore" (put originals back, saving the edited copies) or "keep" (keep the
    edited files, saving the originals). Returns a list of warning strings.
    """
    game = Path(state["game"])
    used, warnings, remaining = [], [], {}
    aside = _aside_dir()
    for key, entry in state["installed"].items():
        rel = entry["rel"]
        target, backup = game / rel, BACKUP / rel
        try:
            if _is_changed(game, entry):
                if changed is None:
                    warnings.append(f"Skipped (changed since apply): {rel}")
                    remaining[key] = entry
                    continue
                if changed == "keep":
                    if entry["original"] and backup.is_file():
                        _set_aside(backup, aside / "original", rel)
                        used.append(backup)
                    continue
                _set_aside(target, aside / "edited", rel)
            if not entry["original"]:
                target.unlink(missing_ok=True)
            elif not backup.is_file():
                warnings.append(f"Skipped (missing backup): {rel}")
            else:
                if not (target.is_file() and _file_sha256(target) == _file_sha256(backup)):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup, target)
                used.append(backup)
        except OSError as error:
            warnings.append(f"Could not restore {rel}: {error}")
            remaining[key] = entry
    if aside.exists():
        warnings.append(f"Copies saved in: {aside}")
    if not remaining:
        _remove_created_dirs(state, game)
        _remove_plugin_lines(state)
    state["installed"] = remaining
    save(state)
    for backup in used:
        backup.unlink(missing_ok=True)
    return warnings


def _track_new_dirs(state, target, game):
    stop = game.resolve()
    created = state.setdefault("created_dirs", [])
    current = target.parent
    while current.resolve() != stop and not current.exists():
        rel = current.relative_to(game).as_posix()
        if rel not in created:
            created.append(rel)
        current = current.parent


def _shared_folder_profile(state):
    """Name of another profile with mods applied to the same or a nested folder."""
    def folder(path):
        return Path(os.path.normcase(os.path.realpath(path)))

    mine = folder(state["game"])
    for name, other in CONFIG.get("games", {}).items():
        if other is state or not other.get("installed") or not other.get("game"):
            continue
        theirs = folder(other["game"])
        if mine.is_relative_to(theirs) or theirs.is_relative_to(mine):
            return name
    return None


def apply_mods(state):
    """Restore, then install enabled mods top to bottom (lower ones win)."""
    other = _shared_folder_profile(state)
    if other:
        raise ValueError(f"'{other}' has mods applied to this folder. Switch to it and restore first.")
    edited = changed_files(state)
    if edited:
        raise ValueError("Changed since apply: " + ", ".join(edited[:5]) + ". Click Restore original first.")
    warnings = restore_all(state)
    if state["installed"]:
        raise OSError("Some files could not be restored: " + "; ".join(warnings[:5]))
    game = Path(state["game"])
    try:
        plan = plan_files(state, game)
    except ValueError as error:
        raise ValueError(f"{error}\n\nNo mods are applied.") from error
    aside = _aside_dir()
    try:
        for key, (rel, source) in plan.items():
            target = game / rel
            original = target.exists()
            if original:
                backup = BACKUP / rel
                # A leftover backup may be the only copy of an original.
                if backup.is_file() and _file_sha256(backup) != _file_sha256(target):
                    _set_aside(backup, aside / "old-backup", rel)
                    warnings.append(f"Saved an older backup of {rel.as_posix()} in: {aside}")
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)
            state["installed"][key] = {"rel": rel.as_posix(), "original": original}
            _track_new_dirs(state, target, game)
    except OSError:
        state["installed"].clear()  # no game file has been written yet
        state.pop("created_dirs", None)
        raise
    finally:
        save(state)  # written before any game file changes, so a crash can be undone
    try:
        for key, (rel, source) in plan.items():
            target = game / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(source, bytes):
                target.write_bytes(source)
            else:
                shutil.copy2(source, target)
            state["installed"][key]["sha256"] = _file_sha256(target)
        save(state)
        name = CONFIG.get("current", "")
        plugins_file = detect_plugins_file(name, game)
        if plugins_file and plan:
            newer = name.lower().replace("\u2122", "").replace("\u00ae", "").strip().endswith(
                ("skyrim special edition", "fallout 4", "starfield"))
            changes = sync_plugins_txt(plugins_file, [str(r) for r, _ in plan.values()], use_asterisk=newer)
            if changes:
                state["plugins_added"] = {
                    "file": str(plugins_file),
                    "names": changes["added"],
                    "enabled": changes["enabled"],
                }
                save(state)
    except OSError as error:
        restore_all(state)
        result = ("Some files could not be undone. Click Restore original." if state["installed"]
                  else "All changes were undone.")
        raise OSError(f"{error}\n{result}") from error
    return warnings


class App(tk.Tk):
    def _apply_theme(self):
        bg, panel, fg, muted, accent, accent_hover, border = (
            "#181a1f", "#21252b", "#e6edf3", "#8b949e", "#3b82f6", "#2563eb", "#30363d"
        )
        self.configure(bg=bg)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=bg, foreground=fg, fieldbackground=panel, bordercolor=border, font=("Segoe UI", 9))
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=fg)
        style.configure("Muted.TLabel", background=bg, foreground=muted)
        style.configure("Title.TLabel", background=bg, foreground=fg, font=("Segoe UI", 12, "bold"))
        style.configure("Status.TLabel", background=panel, foreground=muted, padding=(8, 4))
        style.configure("TButton", background=panel, foreground=fg, borderwidth=1, relief="flat", padding=(10, 5))
        style.map("TButton", background=[("active", "#2d333b"), ("pressed", "#373e47")])
        style.configure("Accent.TButton", background=accent, foreground="#ffffff", font=("Segoe UI", 9, "bold"), padding=(12, 5))
        style.map("Accent.TButton", background=[("active", accent_hover), ("pressed", "#1d4ed8")])
        style.configure("Treeview", background=panel, fieldbackground=panel, foreground=fg, rowheight=26, borderwidth=0)
        style.configure("Treeview.Heading", background="#282c34", foreground=fg, font=("Segoe UI", 9, "bold"), padding=(6, 4))
        style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "#ffffff")])
        style.configure("TCombobox", fieldbackground=panel, background=panel, foreground=fg)

    def __init__(self):
        super().__init__()
        load()
        self.state_data = use(CONFIG["current"])
        self.title("ModSwitch — Universal Loose-File Mod Manager")
        self.geometry("1020x520")
        self.minsize(820, 420)
        self._apply_theme()
        ttk.Style(self).map("TCombobox", fieldbackground=[("readonly", "#21242c")],
                            foreground=[("readonly", "#e5e7eb")],
                            selectbackground=[("readonly", "#21242c")],
                            selectforeground=[("readonly", "#e5e7eb")])

        header = ttk.Frame(self, padding=(12, 10, 12, 4))
        header.pack(fill="x")
        ttk.Label(header, text="ModSwitch", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="  •  PC Mod Manager", style="Muted.TLabel").pack(side="left", pady=(2, 0))
        ttk.Button(header, text="▶ Run Demo", command=self.run_demo).pack(side="right")

        # Animated accent shimmer bar
        self.shimmer = tk.Canvas(self, height=3, bg="#181a1f", highlightthickness=0)
        self.shimmer.pack(fill="x", padx=12, pady=(0, 4))
        self._shimmer_pos = 0
        self._shimmer_bar = self.shimmer.create_rectangle(0, 0, 140, 3, fill="#3b82f6", width=0)
        self._animate_shimmer()

        top = ttk.Frame(self, padding=(12, 4, 12, 8))
        top.pack(fill="x")
        self.games = ttk.Combobox(top, state="readonly", width=26)
        self.games.pack(side="left", padx=(0, 6))
        self.games.bind("<<ComboboxSelected>>", lambda e: self.switch(self.games.get()))
        ttk.Button(top, text="Find my games", command=self.pick_found).pack(side="left", padx=(0, 4))
        ttk.Button(top, text="Popular games", command=self.pick_popular).pack(side="left", padx=(0, 4))
        ttk.Button(top, text="New game…", command=self.new_game).pack(side="left", padx=(0, 4))
        ttk.Button(top, text="Game folder…", command=self.pick_game).pack(side="left")
        self.game_label = ttk.Label(top, style="Muted.TLabel")
        self.game_label.pack(side="left", padx=10)

        self.tree = ttk.Treeview(self, columns=("on", "name", "version", "author"), show="headings")
        for col, width in (("on", 56), ("name", 420), ("version", 90), ("author", 190)):
            self.tree.heading(col, text=col.title())
            self.tree.column(col, width=width, anchor="center" if col == "on" else "w")
        self.tree.pack(fill="both", expand=True, padx=12)
        self.tree.bind("<Double-1>", lambda e: self.toggle())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.describe())
        self.info = ttk.Label(self, padding=(12, 6), wraplength=920, style="Muted.TLabel")
        self.info.pack(fill="x")

        bar = ttk.Frame(self, padding=(12, 6, 12, 8))
        bar.pack(fill="x")
        for text, cmd in (("Add mod…", self.add), ("On / Off", self.toggle), ("Install into…", self.set_into),
                          ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)),
                          ("Remove", self.remove)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="Apply to game", style="Accent.TButton", command=self.apply).pack(side="right")
        ttk.Button(bar, text="Restore original", command=self.restore).pack(side="right", padx=(0, 6))

        self.progress = tk.Canvas(self, height=4, bg="#21252b", highlightthickness=0)
        self.progress.pack(fill="x", side="bottom")
        self._progress_fill = self.progress.create_rectangle(0, 0, 0, 4, fill="#22c55e", width=0)

        self.status = ttk.Label(self, text="Ready • Add a .zip, .7z, or .rar mod to get started", style="Status.TLabel")
        self.status.pack(fill="x", side="bottom")
        self.toast_label = None
        self.refresh()

    def _animate_shimmer(self):
        try:
            w = max(self.shimmer.winfo_width(), 200)
            bar_w = 140
            self._shimmer_pos = (self._shimmer_pos + 6) % (w + bar_w)
            x0 = self._shimmer_pos - bar_w
            self.shimmer.coords(self._shimmer_bar, x0, 0, x0 + bar_w, 3)
            self.after(28, self._animate_shimmer)
        except tk.TclError:
            pass

    def show_toast(self, message, color="#3b82f6", duration=2600):
        if self.toast_label is not None:
            self.toast_label.destroy()
        self.toast_label = tk.Label(
            self, text=f"  {message}  ", bg=color, fg="#ffffff",
            font=("Segoe UI", 9, "bold"), padx=8, pady=5, relief="flat"
        )
        self.toast_label.place(relx=0.98, rely=0.80, anchor="se")
        self.after(duration, lambda: self.toast_label and self.toast_label.destroy())

    def _animate_progress(self, callback=None, step=0):
        w = max(self.progress.winfo_width(), 300)
        if step <= 20:
            self.progress.coords(self._progress_fill, 0, 0, w * (step / 20), 4)
            self.after(18, lambda: self._animate_progress(callback, step + 1))
        else:
            self.progress.coords(self._progress_fill, 0, 0, 0, 4)
            if callback:
                callback()

    def run_demo(self):
        """Interactive sandbox demo showcasing ModSwitch features without touching real games."""
        import tempfile
        demo_dir = Path(tempfile.mkdtemp(prefix="modswitch_demo_"))
        fake_game = demo_dir / "SkyrimSE_Demo"
        (fake_game / "Data").mkdir(parents=True)
        (fake_game / "Data/skyrim.ini").write_text("[General]\nvanilla=1\n", encoding="utf-8")

        profile_name = "Demo: Skyrim SE"
        if profile_name in CONFIG["games"]:
            del CONFIG["games"][profile_name]
        self.create_profile(profile_name)
        self.state_data.update(game=str(fake_game), into="Data", keep=False)
        for mod_name, rel, content in (
            ("HD_Textures_4K", "Data/skyrim.ini", "[General]\nvanilla=0\nresolution=4k\n"),
            ("Better_Weather", "Data/BetterWeather.esp", "ESP_DEMO"),
            ("UI_Tweaks_FOMOD", "Data/ui_tweaks.txt", "hud=compact\n"),
        ):
            target = MODS / mod_name / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            self.state_data["mods"].append({"name": mod_name, "on": True, "into": "", "keep": False})
        save()
        self.refresh()
        self.status["text"] = "Demo running: showcasing load order, backups & clean restore (sandboxed)…"
        self.show_toast("Demo loaded: 3 sample mods staged!", "#8b5cf6")
        self._animate_progress(lambda: self.show_toast("Demo ready • Click Apply to game or Restore original", "#22c55e", 4000))

    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def refresh(self, select=None):
        self.games["values"] = list(CONFIG["games"])
        self.games.set(CONFIG["current"])
        self.game_label["text"] = self.state_data["game"] or "No game folder chosen"
        self.tree.delete(*self.tree.get_children())
        for i, mod in enumerate(self.state_data["mods"]):
            info = mod_info(mod["name"])
            self.tree.insert("", "end", iid=str(i), values=(
                "✔" if mod["on"] else "", info["name"], info["version"], info["author"]))
        if select is not None:
            self.tree.selection_set(str(select))

    def switch(self, name):
        self.state_data = use(name)
        save()
        self.info["text"] = ""
        self.refresh()

    def new_game(self):
        name = (simpledialog.askstring("New game", "Game name:") or "").strip()
        if name and name not in CONFIG["games"]:
            self.create_profile(name)
            self.state_data.update(preset(name))
            self.state_data.pop("name", None)
            save()

    def create_profile(self, name):
        number = 1
        while (ROOT / "games" / str(number)).exists() or any(
                g["dir"] == f"games/{number}" for g in CONFIG["games"].values()):
            number += 1
        CONFIG["games"][name] = new_profile(str(number))
        self.switch(name)

    def pick_found(self):
        games = find_games()
        if not games:
            return messagebox.showinfo("None found", "Use New game, then Game folder.")
        window = tk.Toplevel(self)
        window.title("Installed games")
        search = tk.StringVar()
        ttk.Entry(window, textvariable=search).pack(fill="x", padx=8, pady=8)
        box = tk.Listbox(window, width=60, height=18)
        box.pack(fill="both", expand=True, padx=8)

        def fill(*_):
            box.delete(0, "end")
            for name in sorted(games, key=str.lower):
                if search.get().lower() in name.lower():
                    box.insert("end", name)

        def choose():
            if not box.curselection():
                return
            name = box.get(box.curselection()[0])
            window.destroy()
            if name not in CONFIG["games"]:
                self.create_profile(name)
                self.state_data.update(game=games[name], **preset(name))
                self.state_data.pop("name", None)
                use(name)
                save()
                self.refresh()
            else:
                self.switch(name)

        search.trace_add("write", fill)
        ttk.Button(window, text="Add this game", command=choose).pack(pady=8)
        fill()

    def pick_popular(self):
        window = tk.Toplevel(self)
        window.title("Popular games")
        ttk.Label(window, text="Search popular PC games to auto-fill mod folder defaults:").pack(
            anchor="w", padx=8, pady=(8, 0))
        search = tk.StringVar()
        ttk.Entry(window, textvariable=search).pack(fill="x", padx=8, pady=6)
        box = tk.Listbox(window, width=64, height=18)
        box.pack(fill="both", expand=True, padx=8)
        entries = []

        def fill(*_):
            entries.clear()
            box.delete(0, "end")
            for name, cfg in popular_games(search.get()).items():
                entries.append((name, cfg))
                dest = cfg["into"] or "main folder"
                box.insert("end", f"{name}   →   {dest}")

        def choose():
            if not box.curselection():
                return
            name, cfg = entries[box.curselection()[0]]
            window.destroy()
            if name not in CONFIG["games"]:
                self.create_profile(name)
                self.state_data.update(into=cfg.get("into", ""), keep=cfg.get("keep", False))
                save()
                self.refresh()
                messagebox.showinfo(
                    "Game added",
                    f"{name} added with default folder: {cfg.get('into') or 'main folder'}.\n"
                    "Click “Game folder…” to pick where it is installed.",
                )
            else:
                self.switch(name)

        search.trace_add("write", fill)
        box.bind("<Double-1>", lambda e: choose())
        ttk.Button(window, text="Add selected game", command=choose).pack(pady=8)
        fill()

    def set_into(self):
        i = self.selected()
        if i is None:
            return
        mod = self.state_data["mods"][i]
        text = simpledialog.askstring(
            "Install into", "Subfolder of the game folder (blank = main folder):",
            initialvalue=mod.get("into", ""))
        if text is None:
            return
        text = text.strip().replace("\\", "/").strip("/")
        if ".." in text.split("/") or ":" in text:
            return messagebox.showerror("Invalid", "Use a folder inside the game, such as Data.")
        mod["into"] = text
        save()
        self.info["text"] = "Installs into: " + (text or "main game folder") + ". Click Apply to game."

    def describe(self):
        i = self.selected()
        if i is not None:
            self.info["text"] = mod_info(self.state_data["mods"][i]["name"])["description"]

    def pick_game(self):
        if self.state_data["installed"]:
            return messagebox.showinfo("Mods installed", "Click “Restore original” first.")
        folder = filedialog.askdirectory()
        if folder:
            self.state_data["game"] = folder
            use(CONFIG["current"])
            save()
            self.refresh()

    def _run_fomod_dialog(self, mod_root_dir, fomod_xml):
        data = parse_fomod(fomod_xml)
        if not data["steps"]:
            return True
        win = tk.Toplevel(self)
        win.title(f"FOMOD Installer — {data['name']}")
        win.geometry("580x480")
        win.grab_set()

        container = ttk.Frame(win)
        container.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        canvas = tk.Canvas(container, bg="#181a1f", highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        frame = ttk.Frame(canvas, padding=6)
        frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        selected_getters = []
        for step in data["steps"]:
            ttk.Label(frame, text=step["name"], font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(6, 2))
            for group in step["groups"]:
                gtype = group["type"]
                lf = ttk.LabelFrame(frame, text=group["name"], padding=6)
                lf.pack(fill="x", pady=4)
                if gtype in ("SelectExactlyOne", "SelectAtMostOne"):
                    choice = tk.StringVar(value="0" if gtype == "SelectExactlyOne" else "")
                    if gtype == "SelectAtMostOne":
                        ttk.Radiobutton(lf, text="(None)", variable=choice, value="").pack(anchor="w")
                    for idx, opt in enumerate(group["options"]):
                        ttk.Radiobutton(lf, text=opt["name"], variable=choice, value=str(idx)).pack(anchor="w")
                        selected_getters.append((lambda c=choice, i=str(idx): c.get() == i, opt))
                else:
                    for opt in group["options"]:
                        v = tk.BooleanVar(value=(gtype == "SelectAll"))
                        ttk.Checkbutton(lf, text=opt["name"], variable=v).pack(anchor="w")
                        selected_getters.append((v.get, opt))
        chosen = {"ok": False}

        def confirm():
            chosen["ok"] = True
            win.destroy()

        footer = ttk.Frame(win, padding=(10, 4, 10, 10))
        footer.pack(fill="x", side="bottom")
        ttk.Button(footer, text="Install selected options", style="Accent.TButton", command=confirm).pack(side="right")
        self.wait_window(win)
        if not chosen["ok"]:
            return False
        src_base = fomod_xml.parent.parent
        staged = mod_root_dir.parent / (mod_root_dir.name + "_fomod_tmp")
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        staged.mkdir(parents=True, exist_ok=True)
        for is_selected, opt in selected_getters:
            if not is_selected():
                continue
            for kind, src_rel, dst_rel in opt["files"]:
                src_path = src_base / Path(src_rel.replace("\\", "/"))
                dst_path = staged / Path(dst_rel.replace("\\", "/"))
                if not (src_path.resolve().is_relative_to(src_base.resolve())
                        and dst_path.resolve().is_relative_to(staged.resolve())):
                    shutil.rmtree(staged, ignore_errors=True)
                    raise ValueError("Unsafe path in FOMOD installer")
                if src_path.is_dir():
                    shutil.copytree(src_path, dst_path, dirs_exist_ok=True)
                elif src_path.is_file():
                    dst_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_path, dst_path)
        shutil.rmtree(mod_root_dir, ignore_errors=True)
        staged.replace(mod_root_dir)
        return True

    def add(self):
        for path in filedialog.askopenfilenames(
            filetypes=[("Mods and patches", "*.zip *.7z *.rar " + " ".join("*" + e for e in sorted(PATCH_EXTS))), ("All files", "*.*")]
        ):
            name = Path(path).stem
            dest = MODS / name
            if dest.exists():
                messagebox.showwarning("Already added", name)
                continue
            try:
                if Path(path).suffix.lower() in PATCH_EXTS:
                    dest.mkdir(parents=True)
                    shutil.copy2(path, dest / Path(path).name)
                else:
                    extract_archive(path, dest)
                fomod_xml = find_fomod_config(dest)
                if fomod_xml and messagebox.askyesno(
                    "FOMOD Installer detected",
                    f"{name} includes a FOMOD installer. Run it now to pick options?",
                ):
                    if not self._run_fomod_dialog(dest, fomod_xml):
                        shutil.rmtree(dest, ignore_errors=True)
                        continue
                self.state_data["mods"].append({"name": name, "on": False,
                    "into": self.state_data.get("into", ""), "keep": self.state_data.get("keep", False)})
            except Exception as error:
                shutil.rmtree(dest, ignore_errors=True)
                messagebox.showerror("Could not add " + name, str(error))
        save(self.state_data)
        self.refresh()

    def toggle(self):
        i = self.selected()
        if i is not None:
            mod = self.state_data["mods"][i]
            mod["on"] = not mod["on"]
            save(self.state_data)
            self.refresh(i)

    def move(self, step):
        i, mods = self.selected(), self.state_data["mods"]
        if i is not None and 0 <= i + step < len(mods):
            mods[i], mods[i + step] = mods[i + step], mods[i]
            save(self.state_data)
            self.refresh(i + step)

    def remove(self):
        i = self.selected()
        if i is None:
            return
        if self.state_data["installed"]:
            return messagebox.showinfo("Mods installed", "Click “Restore original” first.")
        if messagebox.askyesno("Remove", "Delete this mod from the manager?"):
            shutil.rmtree(MODS / self.state_data["mods"].pop(i)["name"], ignore_errors=True)
            save(self.state_data)
            self.refresh()

    def run_task(self, task, done):
        if not self.state_data["game"] or not Path(self.state_data["game"]).is_dir():
            return messagebox.showwarning("No game", "Choose the game folder first.")
        try:
            warnings = task(self.state_data)
            if warnings:
                messagebox.showwarning(
                    "Completed with warnings",
                    "\n".join(warnings[:15]) + (f"\n…and {len(warnings) - 15} more." if len(warnings) > 15 else ""),
                )
            else:
                self.show_toast(done, "#22c55e")
        except ValueError as error:
            messagebox.showerror("Failed", str(error))
        except OSError as error:
            messagebox.showerror("Failed", f"{error}\n\nClose the game and try again.")

    def apply(self):
        self.run_task(apply_mods, "Enabled mods are installed.")

    def restore(self):
        changed = None
        edited = changed_files(self.state_data) if self.state_data["installed"] else []
        if edited:
            answer = messagebox.askyesnocancel(
                "Files changed since Apply",
                "\n".join(edited[:10]) + "\n\nYes: put the originals back.\nNo: keep the current files."
                "\n\nThe other version is saved in manager_data either way.")
            if answer is None:
                return
            changed = "restore" if answer else "keep"
        self.run_task(lambda state: restore_all(state, changed), "Game files restored.")


if __name__ == "__main__":
    App().mainloop()
