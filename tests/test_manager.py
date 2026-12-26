import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mod_manager as m


class ManagerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        m.ROOT, m.STATE = self.t / "d", self.t / "d/state.json"
        m.CONFIG.clear()

    def test_apply_and_restore(self):
        game = self.t / "game"
        (game / "Data").mkdir(parents=True)
        (game / "Data/a.txt").write_text("old")
        m.load()
        profile = m.CONFIG["games"]["My game"]
        profile["game"] = str(game)
        m.use("My game")
        for name, into, rel in (("one", "", "Data/a.txt"), ("two", "Data", "b.txt")):
            f = m.MODS / name / rel
            f.parent.mkdir(parents=True)
            f.write_text(name)
            profile["mods"].append({"name": name, "on": True, "into": into})
        m.apply_mods(profile)
        self.assertEqual((game / "Data/a.txt").read_text(), "one")
        self.assertTrue((game / "Data/b.txt").exists())
        m.restore_all(profile)
        self.assertEqual((game / "Data/a.txt").read_text(), "old")
        self.assertFalse((game / "Data/b.txt").exists())

    def test_finds_steam_game(self):
        apps = self.t / "steam/steamapps"
        (apps / "common/SV").mkdir(parents=True)
        (apps / "appmanifest_1.acf").write_text('"name" "Stardew Valley" "installdir" "SV"')
        found = m.find_games([self.t / "steam"], epic=self.t / "none")
        self.assertEqual(list(found), ["Stardew Valley"])
        self.assertEqual(m.preset("Stardew Valley")["into"], "Mods")

    def test_load_order_and_disabled_mod(self):
        game = self.t / "game"
        game.mkdir()
        m.load()
        profile = m.CONFIG["games"]["My game"]
        profile["game"] = str(game)
        m.use("My game")
        for name, on in (("first", True), ("second", True), ("third", False)):
            f = m.MODS / name / "shared.txt"
            f.parent.mkdir(parents=True)
            f.write_text(name)
            profile["mods"].append({"name": name, "on": on, "into": ""})
        m.apply_mods(profile)
        self.assertEqual((game / "shared.txt").read_text(), "second")

    def test_keep_flat_mod_preserves_folder(self):
        game = self.t / "game"
        (game / "Mods").mkdir(parents=True)
        m.load()
        profile = m.CONFIG["games"]["My game"]
        profile["game"] = str(game)
        m.use("My game")
        f = m.MODS / "CoolMod" / "manifest.json"
        f.parent.mkdir(parents=True)
        f.write_text("{}")
        profile["mods"].append({"name": "CoolMod", "on": True, "into": "Mods", "keep": True})
        m.apply_mods(profile)
        self.assertTrue((game / "Mods/CoolMod/manifest.json").exists())
        m.restore_all(profile)
        self.assertFalse((game / "Mods/CoolMod").exists())

    def test_restore_removes_empty_dirs(self):
        game = self.t / "game"
        (game / "Data").mkdir(parents=True)
        m.load()
        profile = m.CONFIG["games"]["My game"]
        profile["game"] = str(game)
        m.use("My game")
        f = m.MODS / "deep" / "Data/sub/nested/file.txt"
        f.parent.mkdir(parents=True)
        f.write_text("hi")
        profile["mods"].append({"name": "deep", "on": True, "into": ""})
        m.apply_mods(profile)
        self.assertTrue((game / "Data/sub/nested/file.txt").exists())
        m.restore_all(profile)
        self.assertFalse((game / "Data/sub").exists())
        self.assertTrue((game / "Data").exists())

    def test_popular_games_search(self):
        all_games = m.popular_games()
        self.assertGreaterEqual(len(all_games), 30)
        hits = m.popular_games("skyrim")
        self.assertIn("The Elder Scrolls V: Skyrim Special Edition", hits)
        self.assertEqual(hits["The Elder Scrolls V: Skyrim Special Edition"]["into"], "Data")

    def test_finds_extra_launcher_games(self):
        xbox = self.t / "XboxGames"
        (xbox / "Starfield/Content").mkdir(parents=True)
        found = m.find_games([self.t / "no_steam"], epic=self.t / "no_epic", extra_roots=[xbox])
        self.assertIn("Starfield", found)
        self.assertTrue(found["Starfield"].endswith("Content"))

    def test_sync_plugins_txt(self):
        plugins = self.t / "plugins.txt"
        plugins.write_text("# comment\n*Existing.esp\n", encoding="utf-8")
        changed = m.sync_plugins_txt(plugins, ["Data/NewMod.esp", "Data/Existing.esp", "Data/tex.dds"])
        self.assertTrue(changed)
        text = plugins.read_text(encoding="utf-8")
        self.assertIn("*Existing.esp", text)
        self.assertIn("*NewMod.esp", text)
        self.assertNotIn("tex.dds", text)

    def test_parse_fomod(self):
        xml = self.t / "fomod/ModuleConfig.xml"
        xml.parent.mkdir(parents=True)
        xml.write_text(
            '<config><moduleName>Demo</moduleName>'
            '<installSteps><installStep name="Step 1"><optionalFileGroups>'
            '<group name="Textures" type="SelectAny"><plugins>'
            '<plugin name="4K"><description>High res</description>'
            '<files><folder source="4k" destination="Data" /></files></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps></config>',
            encoding="utf-8",
        )
        parsed = m.parse_fomod(xml)
        self.assertEqual(parsed["name"], "Demo")
        self.assertEqual(parsed["steps"][0]["groups"][0]["options"][0]["name"], "4K")

    def test_archive_routing_hint_pak(self):
        game = self.t / "ue_game"
        (game / "MyGame/Content/Paks").mkdir(parents=True)
        hint = m.archive_routing_hint(game, "cool_mod_P.pak")
        self.assertEqual(hint, "MyGame/Content/Paks/~mods")

    def test_ips_patch(self):
        rom = b"HELLO_WORLD"
        patch = b"PATCH" + (6).to_bytes(3, "big") + (5).to_bytes(2, "big") + b"MODS!" + b"EOF"
        self.assertEqual(m.apply_ips_patch(rom, patch), b"HELLO_MODS!")

    def test_plugins_added_then_removed_for_store_name(self):
        game = self.t / "sky"
        (game / "Data").mkdir(parents=True)
        local = self.t / "local"
        txt = local / "Skyrim Special Edition/plugins.txt"
        txt.parent.mkdir(parents=True)
        txt.write_text("*Keep.esp\n", encoding="utf-8")
        old = m.os.environ.get("LOCALAPPDATA")
        m.os.environ["LOCALAPPDATA"] = str(local)
        self.addCleanup(lambda: m.os.environ.pop("LOCALAPPDATA") if old is None
                        else m.os.environ.__setitem__("LOCALAPPDATA", old))
        name = "The Elder Scrolls V: Skyrim Special Edition"
        profile = m.new_profile("1")
        profile["game"] = str(game)
        m.CONFIG.update(current=name, games={name: profile})
        m.use(name)
        (m.MODS / "a/Data").mkdir(parents=True)
        (m.MODS / "a/Data/New.esp").write_text("x")
        profile["mods"].append({"name": "a", "on": True, "into": ""})
        m.apply_mods(profile)
        self.assertIn("*New.esp", txt.read_text())
        m.restore_all(profile)
        self.assertEqual(txt.read_text(), "*Keep.esp\n")

    def test_bps_ups_ppf_patches(self):
        def num(n):
            out = bytearray()
            while True:
                x, n = n & 0x7F, n >> 7
                if n == 0:
                    return bytes(out + bytes([0x80 | x]))
                out.append(x)
                n -= 1

        def crc(b):
            return m.zlib.crc32(b).to_bytes(4, "little")

        def sealed(body, old, new):
            body += crc(old) + crc(new)
            return body + crc(body)

        old, new = b"HELLO_WORLD", b"HELLO_12345"
        bps = b"BPS1" + num(11) + num(11) + num(0) + num(5 << 2) + num(4 << 2 | 1) + b"12345"
        self.assertEqual(m.apply_bps_patch(old, sealed(bps, old, new)), new)
        xor = bytes(a ^ b for a, b in zip(old[6:], new[6:]))
        ups = b"UPS1" + num(11) + num(11) + num(6) + xor + b"\0"
        self.assertEqual(m.apply_ups_patch(old, sealed(ups, old, new)), new)
        ppf = b"PPF30\x02" + bytes(50) + bytes(4) + (6).to_bytes(8, "little") + b"\x0512345"
        self.assertEqual(m.apply_ppf_patch(old, ppf), new)

    def test_patch_cheat_apply_and_restore(self):
        game = self.t / "emu"
        game.mkdir()
        (game / "Game.sfc").write_bytes(b"HELLO_WORLD")
        profile = m.new_profile("1")
        profile["game"] = str(game)
        m.CONFIG.update(current="Emu", games={"Emu": profile})
        m.use("Emu")
        (m.MODS / "hack").mkdir(parents=True)
        (m.MODS / "hack/Game.ips").write_bytes(b"PATCH\0\0\x06\0\x05MODS!EOF")
        (m.MODS / "hack/Game.cht").write_text("cheats = 0")
        profile["mods"].append({"name": "hack", "on": True, "into": ""})
        m.apply_mods(profile)
        self.assertEqual((game / "Game.sfc").read_bytes(), b"HELLO_MODS!")
        self.assertTrue((game / "cheats/Game.cht").exists())
        m.restore_all(profile)
        self.assertEqual((game / "Game.sfc").read_bytes(), b"HELLO_WORLD")
        self.assertFalse((game / "cheats").exists())

    def test_restore_skips_externally_updated_file(self):
        game = self.t / "upd"
        (game / "Data").mkdir(parents=True)
        (game / "Data/a.txt").write_text("v1")
        profile = m.new_profile("1")
        profile["game"] = str(game)
        m.CONFIG.update(current="Game", games={"Game": profile})
        m.use("Game")
        (m.MODS / "mod/Data").mkdir(parents=True)
        (m.MODS / "mod/Data/a.txt").write_text("mod")
        profile["mods"].append({"name": "mod", "on": True, "into": ""})
        m.apply_mods(profile)
        # Simulate a game update replacing the file
        (game / "Data/a.txt").write_text("v2")
        warnings = m.restore_all(profile)
        self.assertEqual((game / "Data/a.txt").read_text(), "v2")
        self.assertEqual(len(warnings), 1)

    def test_restore_skips_missing_backup(self):
        game = self.t / "miss"
        (game / "Data").mkdir(parents=True)
        (game / "Data/a.txt").write_text("old_a")
        (game / "Data/b.txt").write_text("old_b")
        profile = m.new_profile("1")
        profile["game"] = str(game)
        m.CONFIG.update(current="Game", games={"Game": profile})
        m.use("Game")
        (m.MODS / "mod/Data").mkdir(parents=True)
        (m.MODS / "mod/Data/a.txt").write_text("mod_a")
        (m.MODS / "mod/Data/b.txt").write_text("mod_b")
        profile["mods"].append({"name": "mod", "on": True, "into": ""})
        m.apply_mods(profile)
        (m.BACKUP / "Data/a.txt").unlink()
        warnings = m.restore_all(profile)
        self.assertEqual((game / "Data/b.txt").read_text(), "old_b")
        self.assertEqual(len(warnings), 1)

    def test_plugins_surrogateescape_and_enable_existing(self):
        game = self.t / "sky2"
        (game / "Data").mkdir(parents=True)
        local = self.t / "local2"
        txt = local / "Skyrim Special Edition/plugins.txt"
        txt.parent.mkdir(parents=True)
        # Include a raw Windows-1252 accented byte (0xe9 = é)
        txt.write_bytes(b"*Caf\xe9.esp\nDisabled.esp\n")
        old = m.os.environ.get("LOCALAPPDATA")
        m.os.environ["LOCALAPPDATA"] = str(local)
        self.addCleanup(lambda: m.os.environ.pop("LOCALAPPDATA") if old is None
                        else m.os.environ.__setitem__("LOCALAPPDATA", old))
        name = "The Elder Scrolls V: Skyrim Special Edition"
        profile = m.new_profile("1")
        profile["game"] = str(game)
        m.CONFIG.update(current=name, games={name: profile})
        m.use(name)
        (m.MODS / "a/Data").mkdir(parents=True)
        (m.MODS / "a/Data/Disabled.esp").write_text("x")
        (m.MODS / "a/Data/BrandNew.esp").write_text("x")
        profile["mods"].append({"name": "a", "on": True, "into": ""})
        m.apply_mods(profile)
        raw_after = txt.read_bytes()
        self.assertIn(b"*Caf\xe9.esp", raw_after)
        self.assertIn(b"*Disabled.esp", raw_after)
        self.assertIn(b"*BrandNew.esp", raw_after)
        m.restore_all(profile)
        raw_restored = txt.read_bytes()
        self.assertIn(b"*Caf\xe9.esp", raw_restored)
        self.assertIn(b"Disabled.esp", raw_restored.splitlines())
        self.assertNotIn(b"BrandNew.esp", raw_restored)

    def make(self, files, mod, into=""):
        game = self.t / "g"
        for rel, text in files.items():
            (game / rel).parent.mkdir(parents=True, exist_ok=True)
            (game / rel).write_text(text)
        profile = m.new_profile("1")
        profile["game"] = str(game)
        m.CONFIG.update(current="Game", games={"Game": profile})
        m.use("Game")
        for rel, text in mod.items():
            (m.MODS / "mod" / rel).parent.mkdir(parents=True, exist_ok=True)
            (m.MODS / "mod" / rel).write_text(text)
        profile["mods"].append({"name": "mod", "on": True, "into": into})
        return game, profile

    def test_edited_file_keeps_original(self):
        game, profile = self.make({"a.ini": "original"}, {"a.ini": "mod"})
        m.apply_mods(profile)
        (game / "a.ini").write_text("edited")
        m.restore_all(profile)
        with self.assertRaises(ValueError):
            m.apply_mods(profile)
        m.restore_all(profile, "restore")
        self.assertEqual((game / "a.ini").read_text(), "original")
        saved = list((m.BACKUP.parent / "changed").rglob("a.ini"))
        self.assertEqual(saved[0].read_text(), "edited")

    def test_keep_edited_file_saves_original(self):
        game, profile = self.make({"a.ini": "original"}, {"a.ini": "mod"})
        m.apply_mods(profile)
        (game / "a.ini").write_text("edited")
        m.restore_all(profile, "keep")
        self.assertEqual((game / "a.ini").read_text(), "edited")
        self.assertFalse(profile["installed"])
        saved = list((m.BACKUP.parent / "changed").rglob("a.ini"))
        self.assertEqual(saved[0].read_text(), "original")

    def test_content_folder_is_not_a_wrapper(self):
        game, profile = self.make({"Data/x.esm": ""}, {"textures/armor/a.dds": "t"}, "Data")
        m.apply_mods(profile)
        self.assertTrue((game / "Data/textures/armor/a.dds").exists())

    def test_logicmods_pak_is_not_moved(self):
        game, profile = self.make({"G/Content/Paks/base.pak": ""}, {"G/Content/Paks/LogicMods/x.pak": "p"})
        m.apply_mods(profile)
        self.assertTrue((game / "G/Content/Paks/LogicMods/x.pak").exists())

    def test_second_profile_on_same_folder_is_refused(self):
        game, profile = self.make({"a.ini": "original"}, {"a.ini": "mod"})
        m.apply_mods(profile)
        other = m.new_profile("2")
        other["game"] = str(game)
        m.CONFIG["games"]["Other"] = other
        m.use("Other")
        with self.assertRaises(ValueError):
            m.apply_mods(other)

    def test_failed_apply_is_rolled_back(self):
        game, profile = self.make({"a": "A", "z": "Z"}, {"a": "1", "z": "2"})
        real, written = m.shutil.copy2, []

        def locked_second_file(source, target):
            if Path(target).parent == game:
                written.append(target)
                if len(written) == 2:
                    raise PermissionError("locked")
            return real(source, target)

        m.shutil.copy2 = locked_second_file
        self.addCleanup(setattr, m.shutil, "copy2", real)
        with self.assertRaises(OSError):
            m.apply_mods(profile)
        self.assertEqual([(game / n).read_text() for n in "az"], ["A", "Z"])
        self.assertFalse(profile["installed"])


if __name__ == "__main__":
    unittest.main()
