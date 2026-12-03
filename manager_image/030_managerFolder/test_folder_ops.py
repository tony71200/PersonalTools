import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import folder_ops as ops


def make(path: Path, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


class TempDirTest(unittest.TestCase):
    """Thư mục tạm self.root; ops.trash được thay bằng hàm chuyển vào thư mục rác tạm."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        trash_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(trash_tmp.cleanup)
        trash_dir = Path(trash_tmp.name)
        self.trashed: list[Path] = []

        def fake_trash(path):
            path = Path(path)
            if not os.path.lexists(path):
                raise OSError(f"{path}: không tồn tại.")
            os.replace(path, trash_dir / f"{len(self.trashed)}_{path.name}")
            self.trashed.append(path)

        patcher = mock.patch.object(ops, "trash", fake_trash)
        patcher.start()
        self.addCleanup(patcher.stop)


class ListingTest(TempDirTest):
    def test_natural_key_orders_numbers_as_numbers(self):
        names = ["Group_10", "Group_2", "Group_1", "Group_21", "Group_3"]
        self.assertEqual(
            sorted(names, key=ops.natural_key),
            ["Group_1", "Group_2", "Group_3", "Group_10", "Group_21"],
        )

    def test_natural_key_handles_spaces_and_several_numbers(self):
        names = [
            "Krea2_Ryo and Aust1n_0_234_00001.png",
            "Krea2_Ryo and Aust1n_0_224_00001.png",
            "Krea2_Ryo and Aust1n_0_30_00001.png",
        ]
        self.assertEqual(
            sorted(names, key=ops.natural_key),
            [names[2], names[1], names[0]],
        )

    def test_natural_key_ignores_case_and_odd_digits(self):
        self.assertEqual(sorted(["b", "A", "a²"], key=ops.natural_key), ["A", "a²", "b"])

    def test_list_subfolders_sorted_and_only_folders(self):
        for name in ("Group_10", "Group_2", "Group_1"):
            (self.root / name).mkdir()
        make(self.root / "note.txt")
        self.assertEqual(
            [p.name for p in ops.list_subfolders(self.root)],
            ["Group_1", "Group_2", "Group_10"],
        )

    def test_list_images_filters_extensions(self):
        folder = self.root / "f"
        for name in ("10.png", "2.WEBP", "1.jpg", "1.txt", "x.json"):
            make(folder / name)
        (folder / "sub.png").mkdir()
        self.assertEqual([p.name for p in ops.list_images(folder)], ["1.jpg", "2.WEBP", "10.png"])
        self.assertEqual(ops.count_images(folder), 3)
        self.assertEqual(ops.count_files(folder), 5)
        self.assertEqual(ops.count_images(self.root / "missing"), 0)

    def test_count_images_deep_skips_direct_images(self):
        a = self.root / "A"
        make(a / "1.png")
        make(a / "B" / "2.png")
        make(a / "B" / "n.txt")
        make(a / "B" / "C" / "3.jpg")
        self.assertEqual(ops.count_images(a), 1)
        self.assertEqual(ops.count_images_deep(a), 2)
        self.assertEqual(ops.count_images_deep(a / "B" / "C"), 0)
        self.assertEqual(ops.count_images_deep(self.root / "missing"), 0)

    def test_all_folders_in_tree_order(self):
        for name in ("Group_10", "Group_2/x", "Group_1"):
            (self.root / name).mkdir(parents=True)
        self.assertEqual(
            ops.all_folders(self.root),
            [self.root / "Group_1", self.root / "Group_2", self.root / "Group_2" / "x", self.root / "Group_10"],
        )

    def test_file_group_takes_same_stem_only(self):
        folder = self.root / "f"
        for name in ("001.png", "001.txt", "001.json", "0010.png", "002.png"):
            make(folder / name)
        self.assertEqual(
            [p.name for p in ops.file_group(folder / "001.png")],
            ["001.json", "001.png", "001.txt"],
        )

    def test_same_path_ignores_case_on_windows_and_dots(self):
        a = self.root / "Group_1"
        self.assertTrue(ops.same_path(a, self.root / "x" / ".." / "Group_1"))


class NamingTest(TempDirTest):
    def test_parse_folder_name(self):
        self.assertEqual(ops.parse_folder_name("Group_12"), ("Group", 12, 2))
        self.assertEqual(ops.parse_folder_name("007"), ("", 7, 3))
        self.assertEqual(ops.parse_folder_name("a_b_3"), ("a_b", 3, 1))
        self.assertIsNone(ops.parse_folder_name("misc"))
        self.assertIsNone(ops.parse_folder_name("_5"))
        self.assertIsNone(ops.parse_folder_name("Group12"))

    def test_format_folder_name(self):
        self.assertEqual(ops.format_folder_name("", 8, 3), "008")
        self.assertEqual(ops.format_folder_name("Group", 35, 1), "Group_35")
        self.assertEqual(ops.format_folder_name("Post", 100, 2), "Post_100")

    def test_next_folder_name_uses_same_prefix_and_width(self):
        for n in range(1, 35):
            (self.root / f"Group_{n}").mkdir()
        for name in ("Post_07", "007", "012", "misc"):
            (self.root / name).mkdir()
        self.assertEqual(ops.next_folder_name(self.root, "Group_12"), "Group_35")
        self.assertEqual(ops.next_folder_name(self.root, "Post_07"), "Post_08")
        self.assertEqual(ops.next_folder_name(self.root, "007"), "013")
        self.assertEqual(ops.next_folder_name(self.root, "misc"), "misc_1")

    def test_merge_target_takes_smallest_number(self):
        root = self.root
        self.assertEqual(ops.merge_target([root / "Group_12", root / "Post_3", root / "misc"]), root / "Post_3")
        self.assertEqual(ops.merge_target([root / "Post_3", root / "Group_3"]), root / "Group_3")
        self.assertIsNone(ops.merge_target([root / "misc", root / "other"]))

    def test_grid_columns(self):
        cases = {300: 1, 400: 1, 799: 1, 800: 2, 1199: 2, 1200: 3, 2000: 3}
        for width, columns in cases.items():
            self.assertEqual(ops.grid_columns(width), columns, width)

    def test_create_folder(self):
        self.assertEqual(ops.create_folder(self.root, " Group_1 "), self.root / "Group_1")
        self.assertTrue((self.root / "Group_1").is_dir())
        for bad in ("Group_1", "", "a:b", "x.", "..", "a/b"):
            with self.assertRaises(ValueError, msg=bad):
                ops.create_folder(self.root, bad)


DAY = date(2026, 12, 3)
GROUP2 = [{"tag": "text", "value": "Group"}, {"tag": "num", "width": 2}]


class TemplateTest(TempDirTest):
    def test_validate_template_accepts_good(self):
        self.assertIsNone(ops.validate_template(GROUP2))
        self.assertIsNone(ops.validate_template([{"tag": "num", "width": 3}]))
        self.assertIsNone(ops.validate_template([{"tag": "stem"}, {"tag": "num", "width": 1}]))

    def test_validate_template_rejects_bad(self):
        bad = [
            None,
            [],
            [{"tag": "text", "value": "a"}],
            [{"tag": "num", "width": 1}, {"tag": "text", "value": "a"}],
            [{"tag": "num", "width": 1}, {"tag": "num", "width": 1}],
            [{"tag": "bogus"}, {"tag": "num", "width": 1}],
            [{"tag": "text", "value": "  "}, {"tag": "num", "width": 1}],
            [{"tag": "num", "width": 5}],
            ["text", {"tag": "num", "width": 1}],
        ]
        for tokens in bad:
            self.assertIsNotNone(ops.validate_template(tokens), tokens)
        stem = [{"tag": "stem"}, {"tag": "num", "width": 1}]
        self.assertIsNotNone(ops.validate_template(stem, allow_stem=False))

    def test_render_name_each_tag(self):
        parent = self.root / "dup"
        self.assertEqual(ops.render_name(GROUP2, 1, parent, today=DAY), "Group_01")
        tokens = [{"tag": "parent"}, {"tag": "date"}, {"tag": "num", "width": 3}]
        self.assertEqual(ops.render_name(tokens, 7, parent, today=DAY), "dup_20261203_007")
        tokens = [{"tag": "stem"}, {"tag": "num", "width": 1}]
        self.assertEqual(ops.render_name(tokens, 2, parent, stem="a", today=DAY), "a_2")
        self.assertEqual(ops.render_name([{"tag": "num", "width": 3}], 7, parent), "007")
        self.assertEqual(ops.render_name(GROUP2, 123, parent), "Group_123")

    def test_next_template_name(self):
        for name in ("Group_01", "Group_07", "Post_3", "misc"):
            (self.root / name).mkdir()
        self.assertEqual(ops.next_template_name(self.root, GROUP2), "Group_08")
        self.assertEqual(ops.next_template_name(self.root, [{"tag": "text", "value": "New"}, {"tag": "num", "width": 1}]), "New_1")
        (self.root / "P" / "P_4").mkdir(parents=True)
        self.assertEqual(ops.next_template_name(self.root / "P", [{"tag": "parent"}, {"tag": "num", "width": 1}]), "P_5")

    def test_validate_name(self):
        self.assertEqual(ops.validate_name(" a "), "a")
        for bad in ("", "a:b", "x.", "..", "a/b", "a?b"):
            with self.assertRaises(ValueError, msg=bad):
                ops.validate_name(bad)


class TransferTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.src = self.root / "Group_1"
        self.dst = self.root / "Group_2"
        self.dst.mkdir(parents=True)
        make(self.src / "001.png", b"image")
        make(self.src / "001.txt", b"prompt")

    def names(self, folder):
        return sorted(p.name for p in folder.iterdir())

    def test_move_takes_companions(self):
        report = ops.transfer([self.src / "001.png"], self.dst, "move")
        self.assertEqual(self.names(self.dst), ["001.png", "001.txt"])
        self.assertEqual(self.names(self.src), [])
        self.assertEqual(len(report.done), 2)
        self.assertEqual(report.errors, [])

    def test_copy_keeps_source(self):
        report = ops.transfer([self.src / "001.png"], self.dst, "copy")
        self.assertEqual(self.names(self.dst), ["001.png", "001.txt"])
        self.assertEqual(self.names(self.src), ["001.png", "001.txt"])
        self.assertEqual(len(report.done), 2)

    def test_identical_move_trashes_source(self):
        make(self.dst / "001.png", b"image")
        report = ops.transfer([self.src / "001.png"], self.dst, "move")
        self.assertEqual(report.identical, [self.src / "001.png"])
        self.assertEqual(self.trashed, [self.src / "001.png"])
        self.assertEqual(self.names(self.dst), ["001.png", "001.txt"])
        self.assertEqual(report.renamed, [])

    def test_identical_copy_skips_without_trash(self):
        make(self.dst / "001.png", b"image")
        report = ops.transfer([self.src / "001.png"], self.dst, "copy")
        self.assertEqual(report.identical, [self.src / "001.png"])
        self.assertEqual(self.trashed, [])
        self.assertTrue((self.src / "001.png").exists())

    def test_conflict_renames_whole_group(self):
        make(self.dst / "001.png", b"other image")
        report = ops.transfer([self.src / "001.png"], self.dst, "move")
        self.assertEqual(self.names(self.dst), ["001.png", "001_1.png", "001_1.txt"])
        self.assertEqual(sorted(report.renamed), [("001.png", "001_1.png"), ("001.txt", "001_1.txt")])

    def test_conflict_skips_taken_suffix(self):
        make(self.dst / "001.png", b"other image")
        make(self.dst / "001_1.txt", b"taken")
        ops.transfer([self.src / "001.png"], self.dst, "move")
        self.assertIn("001_2.png", self.names(self.dst))
        self.assertIn("001_2.txt", self.names(self.dst))

    def test_same_folder_does_nothing(self):
        report = ops.transfer([self.src / "001.png"], self.src, "move")
        self.assertEqual(report.done, [])
        self.assertEqual(len(report.same_folder), 2)

    def test_missing_source_is_error(self):
        report = ops.transfer([self.src / "nope.png"], self.dst, "move")
        self.assertEqual(len(report.errors), 1)
        self.assertEqual(report.done, [])

    def test_group_selected_twice_moves_once(self):
        report = ops.transfer([self.src / "001.png", self.src / "001.txt"], self.dst, "move")
        self.assertEqual(len(report.done), 2)
        self.assertEqual(report.errors, [])

    def test_trash_files_takes_companions(self):
        count, errors = ops.trash_files([self.src / "001.png"])
        self.assertEqual((count, errors), (2, []))
        self.assertEqual(self.names(self.src), [])


class UndoTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.src = self.root / "Group_1"
        self.dst = self.root / "Group_2"
        self.dst.mkdir(parents=True)
        make(self.src / "001.png", b"image")
        make(self.src / "001.txt", b"prompt")

    def test_undo_move_puts_files_back(self):
        report = ops.transfer([self.src / "001.png"], self.dst, "move")
        self.assertEqual(ops.undo(report), [])
        self.assertEqual(sorted(p.name for p in self.src.iterdir()), ["001.png", "001.txt"])
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_undo_copy_trashes_copies(self):
        report = ops.transfer([self.src / "001.png"], self.dst, "copy")
        self.assertEqual(ops.undo(report), [])
        self.assertEqual(list(self.dst.iterdir()), [])
        self.assertEqual(sorted(p.name for p in self.trashed), ["001.png", "001.txt"])
        self.assertTrue((self.src / "001.png").exists())

    def test_undo_skips_when_original_taken(self):
        report = ops.transfer([self.src / "001.png"], self.dst, "move")
        make(self.src / "001.png", b"new one")
        problems = ops.undo(report)
        self.assertEqual(len(problems), 1)
        self.assertTrue((self.dst / "001.png").exists())
        self.assertEqual((self.src / "001.png").read_bytes(), b"new one")
        self.assertTrue((self.src / "001.txt").exists())

    def test_undo_recreates_removed_source_folder(self):
        report = ops.transfer([self.src / "001.png"], self.dst, "move")
        self.src.rmdir()
        self.assertEqual(ops.undo(report), [])
        self.assertTrue((self.src / "001.png").exists())


class RenameTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.f = self.root / "f"

    def files(self):
        return sorted(p.name for p in self.f.iterdir())

    def test_rename_cycle_then_undo(self):
        f = self.f
        for n in (1, 2, 3):
            make(f / f"{n}.png", str(n).encode())
        pairs = [(f / "1.png", f / "2.png"), (f / "2.png", f / "3.png"), (f / "3.png", f / "1.png")]
        self.assertEqual(ops.rename_conflicts(pairs), [])
        report = ops.rename_paths(pairs, "Đổi tên 3 ảnh")
        self.assertEqual(report.errors, [])
        self.assertEqual(report.label, "Đổi tên 3 ảnh")
        self.assertEqual(self.files(), ["1.png", "2.png", "3.png"])
        self.assertEqual([(f / f"{n}.png").read_bytes() for n in (1, 2, 3)], [b"3", b"1", b"2"])
        self.assertEqual(ops.undo(report), [])
        self.assertEqual([(f / f"{n}.png").read_bytes() for n in (1, 2, 3)], [b"1", b"2", b"3"])
        self.assertEqual(self.files(), ["1.png", "2.png", "3.png"])

    def test_failed_stage_restores_names(self):
        make(self.f / "a.png")
        report = ops.rename_paths([(self.f / "a.png", self.f / "b.png"), (self.f / "missing.png", self.f / "c.png")])
        self.assertEqual(report.done, [])
        self.assertEqual(len(report.errors), 1)
        self.assertEqual(self.files(), ["a.png"])

    def test_image_pairs_take_companions_in_natural_order(self):
        for name in ("10.png", "2.png", "2.txt"):
            make(self.f / name)
        tokens = [{"tag": "text", "value": "a"}, {"tag": "num", "width": 2}]
        pairs = ops.image_rename_pairs([self.f / "10.png", self.f / "2.png"], tokens)
        self.assertEqual(
            [(o.name, n.name) for o, n in pairs],
            [("2.png", "a_01.png"), ("2.txt", "a_01.txt"), ("10.png", "a_02.png")],
        )
        stem = [{"tag": "stem"}, {"tag": "num", "width": 1}]
        self.assertEqual(ops.image_rename_pairs([self.f / "2.png"], stem)[0][1].name, "2_1.png")

    def test_folder_rename_and_undo(self):
        (self.root / "b").mkdir()
        make(self.root / "a" / "x.png")
        tokens = [{"tag": "text", "value": "G"}, {"tag": "num", "width": 1}]
        pairs = ops.folder_rename_pairs([self.root / "b", self.root / "a"], tokens)
        self.assertEqual([(o.name, n.name) for o, n in pairs], [("a", "G_1"), ("b", "G_2")])
        report = ops.rename_paths(pairs)
        self.assertEqual(report.errors, [])
        self.assertTrue((self.root / "G_1" / "x.png").exists())
        self.assertEqual(ops.undo(report), [])
        self.assertTrue((self.root / "a" / "x.png").exists())
        self.assertTrue((self.root / "b").is_dir())

    def test_single_rename_pairs(self):
        make(self.f / "1.png")
        make(self.f / "1.txt")
        self.assertEqual(
            [(o.name, n.name) for o, n in ops.single_rename_pairs(self.f / "1.png", " z ")],
            [("1.png", "z.png"), ("1.txt", "z.txt")],
        )
        self.assertEqual(ops.single_rename_pairs(self.f, "g"), [(self.f, self.root / "g")])
        with self.assertRaises(ValueError):
            ops.single_rename_pairs(self.f / "1.png", "a?b")

    def test_rename_conflicts(self):
        f = self.f
        for name in ("a.png", "b.png", "other.png"):
            make(f / name)
        self.assertEqual(ops.rename_conflicts([(f / "a.png", f / "x.png"), (f / "b.png", f / "x.png")]), [f / "x.png"])
        self.assertEqual(ops.rename_conflicts([(f / "a.png", f / "other.png")]), [f / "other.png"])
        self.assertEqual(ops.rename_conflicts([(f / "a.png", f / "b.png"), (f / "b.png", f / "a.png")]), [])
        self.assertEqual(ops.rename_conflicts([(f / "a.png", f / "a?b.png")]), [f / "a?b.png"])


class MergeTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.g1 = self.root / "Group_1"
        self.g2 = self.root / "Group_2"
        self.g3 = self.root / "Group_3"
        make(self.g1 / "a.png", b"a")
        make(self.g2 / "b.png", b"b")
        make(self.g2 / "b.txt", b"prompt")
        make(self.g3 / "c.png", b"c")

    def test_merge_moves_everything_and_removes_empty(self):
        result = ops.merge_folders(self.g1, [self.g2, self.g3])
        self.assertEqual(sorted(p.name for p in self.g1.iterdir()), ["a.png", "b.png", "b.txt", "c.png"])
        self.assertEqual(result.removed, [self.g2, self.g3])
        self.assertEqual(result.leftovers, {})
        self.assertFalse(self.g2.exists())

    def test_merge_reports_leftovers(self):
        (self.g2 / "sub").mkdir()
        result = ops.merge_folders(self.g1, [self.g2])
        self.assertEqual(result.leftovers, {self.g2: ["sub"]})
        self.assertTrue(self.g2.exists())

    def test_merge_ignores_target_in_sources(self):
        result = ops.merge_folders(self.g1, [self.g1, self.g2])
        self.assertTrue(self.g1.exists())
        self.assertEqual(result.removed, [self.g2])

    def test_undo_after_merge_restores_folder(self):
        result = ops.merge_folders(self.g1, [self.g2])
        self.assertEqual(ops.undo(result.report), [])
        self.assertEqual(sorted(p.name for p in self.g2.iterdir()), ["b.png", "b.txt"])


class CleanupTest(TempDirTest):
    def test_find_empty_folders_topmost_only(self):
        r = self.root
        (r / "A" / "x" / "y").mkdir(parents=True)
        make(r / "B" / "keep.png")
        (r / "B" / "e").mkdir()
        make(r / "C" / "Thumbs.db")
        make(r / "D" / "note.txt")
        self.assertEqual(ops.find_empty_folders(r), [r / "A", r / "B" / "e", r / "C"])

    def test_find_empty_never_returns_base(self):
        self.assertEqual(ops.find_empty_folders(self.root), [])

    def test_find_single_image_folders(self):
        r = self.root
        make(r / "ok" / "a.png")
        make(r / "ok" / "a.txt")
        make(r / "ok" / "desktop.ini")
        make(r / "two" / "a.png")
        make(r / "two" / "b.png")
        make(r / "odd" / "a.png")
        make(r / "odd" / "b.txt")
        make(r / "nest" / "a.png")
        make(r / "nest" / "sub" / "s.png")
        make(r / "root.png")
        self.assertEqual(
            ops.find_single_image_folders(r),
            [(r / "nest" / "sub", r / "nest" / "sub" / "s.png"), (r / "ok", r / "ok" / "a.png")],
        )

    def test_flatten_moves_image_up_then_undo(self):
        g = self.root / "G"
        make(g / "one" / "a.png", b"a")
        make(g / "one" / "a.txt", b"t")
        make(g / "one" / "Thumbs.db")
        report = ops.flatten_folders(ops.find_single_image_folders(self.root), self.root)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.label, "Gỡ 1 folder 1 ảnh")
        self.assertEqual(sorted(p.name for p in g.iterdir()), ["a.png", "a.txt"])
        self.assertEqual(ops.undo(report), [])
        self.assertEqual(sorted(p.name for p in (g / "one").iterdir()), ["a.png", "a.txt"])

    def test_flatten_renames_on_conflict(self):
        g = self.root / "G"
        make(g / "a.png", b"other")
        make(g / "one" / "a.png", b"a")
        report = ops.flatten_folders([(g / "one", g / "one" / "a.png")], self.root)
        self.assertEqual(sorted(p.name for p in g.iterdir()), ["a.png", "a_1.png"])
        self.assertEqual(report.renamed, [("a.png", "a_1.png")])

    def test_flatten_identical_trashes_source_and_removes_folder(self):
        g = self.root / "G"
        make(g / "a.png", b"a")
        make(g / "one" / "a.png", b"a")
        make(g / "one" / "a.txt", b"t")
        report = ops.flatten_folders([(g / "one", g / "one" / "a.png")], self.root)
        self.assertEqual(report.identical, [g / "one" / "a.png"])
        self.assertEqual(sorted(p.name for p in g.iterdir()), ["a.png", "a.txt"])


class SettingsTest(TempDirTest):
    def test_settings_path_uses_appdata(self):
        with mock.patch.dict(os.environ, {"APPDATA": str(self.root)}):
            self.assertEqual(ops.settings_path(), self.root / "ManagerFolder3" / "settings.json")

    def test_settings_path_without_appdata(self):
        home = {"USERPROFILE": str(self.root), "HOME": str(self.root)}
        with mock.patch.dict(os.environ, home, clear=True):
            self.assertEqual(ops.settings_path(), self.root / ".manager_folder3" / "settings.json")

    def test_load_missing_bad_or_wrong_type_gives_empty(self):
        path = self.root / "s.json"
        self.assertEqual(ops.load_settings(path), {})
        path.write_text("{oops", encoding="utf-8")
        self.assertEqual(ops.load_settings(path), {})
        path.write_text("[1, 2]", encoding="utf-8")
        self.assertEqual(ops.load_settings(path), {})

    def test_save_then_load(self):
        path = self.root / "sub" / "s.json"
        ops.save_settings({"last_base": "D:\\Ảnh"}, path)
        self.assertEqual(ops.load_settings(path), {"last_base": "D:\\Ảnh"})
        self.assertEqual([p.name for p in path.parent.iterdir()], ["s.json"])


class UiSmokeTest(TempDirTest):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        from PyQt5.QtGui import QColor, QImage

        import manager_folder3 as ui

        self.ui = ui
        self.base = self.root / "base"
        for n in (1, 2, 3, 10, 11):
            folder = self.base / f"Group_{n}"
            folder.mkdir(parents=True)
            for k in (1, 2):
                image = QImage(8, 8, QImage.Format_RGB32)
                image.fill(QColor("red"))
                # Tên khác nhau giữa các folder để move không đụng file trùng (trùng thì có popup modal).
                self.assertTrue(image.save(str(folder / f"g{n}_{k}.png")))
        self.settings_file = self.root / "settings.json"
        self.win = self.new_window()
        self.win.set_base(self.base)

    def new_window(self, settings_file=None):
        win = self.ui.MainWindow(settings_file=settings_file or self.settings_file)
        self.addCleanup(self.close_window, win)
        return win

    def test_menu_bar_has_menus_and_shortcuts(self):
        titles = [a.text() for a in self.win.menuBar().actions()]
        self.assertEqual(titles, ["Tệp", "Sửa", "Folder", "Ảnh", "Dọn dẹp", "Xem"])
        expected = {
            "pick_base": "Ctrl+O", "refresh": "F5", "quit": "Ctrl+Q",
            "undo": "Ctrl+Z", "trash": "Del",
            "new_folder": "Ctrl+Shift+N", "split": "Ctrl+N", "merge": "Ctrl+M",
            "copy_to": "Ctrl+Shift+C", "move_to": "Ctrl+Shift+M",
            "tree_mode": "Ctrl+T", "dock_mode": "Ctrl+G", "log": "Ctrl+L",
        }
        for key, shortcut in expected.items():
            self.assertEqual(self.win.acts[key].shortcut().toString(), shortcut, key)

    def test_rename_folder_follows_dock_and_undo(self):
        dock = self.win.open_folder(self.base / "Group_2")
        self.win.rename_one(self.base / "Group_2", "Moi")
        self.assertEqual(dock.pane.folder, self.base / "Moi")
        self.assertEqual(len(dock.pane.paths), 2)
        self.assertIn(("Moi", "2"), self.tree_rows())
        self.win.undo_last()
        self.assertEqual(dock.pane.folder, self.base / "Group_2")
        self.assertTrue((self.base / "Group_2" / "g2_1.png").exists())

    def test_rename_image_takes_companion(self):
        (self.base / "Group_1" / "g1_1.txt").write_text("p", encoding="utf-8")
        self.win.rename_one(self.base / "Group_1" / "g1_1.png", "z")
        self.assertTrue((self.base / "Group_1" / "z.png").exists())
        self.assertTrue((self.base / "Group_1" / "z.txt").exists())

    def test_renumber_folders_and_undo(self):
        tokens = [{"tag": "text", "value": "Group"}, {"tag": "num", "width": 2}]
        pairs = ops.folder_rename_pairs(ops.list_subfolders(self.base), tokens)
        self.win.rename_items(pairs, "Đánh số lại 5 folder")
        self.assertEqual([r[0] for r in self.tree_rows()], ["Group_01", "Group_02", "Group_03", "Group_04", "Group_05"])
        self.win.undo_last()
        self.assertEqual([r[0] for r in self.tree_rows()], ["Group_1", "Group_2", "Group_3", "Group_10", "Group_11"])

    def test_rename_dialog_blocks_conflicts_and_inserts_before_number(self):
        from PyQt5.QtWidgets import QDialogButtonBox

        dialog = self.ui.RenameDialog(self.win, "t", [{"tag": "num", "width": 1}], "folder", lambda tokens: [("a", "b", True)])
        self.assertFalse(dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())
        dialog.editor._insert("date")
        self.assertEqual([t["tag"] for t in dialog.tokens()], ["date", "num"])
        dialog.deleteLater()

    def test_template_falls_back_to_default(self):
        self.win.settings["image_template"] = [{"tag": "text", "value": "x"}]
        self.assertEqual(self.win.template("image_template"), self.ui.DEFAULT_TEMPLATES["image_template"])

    def test_rename_action_has_f2(self):
        self.assertEqual(self.win.acts["rename"].shortcut().toString(), "F2")
        for key in ("folder_format", "renumber", "batch_rename"):
            self.assertIn(key, self.win.acts)

    def test_trash_empty_folders(self):
        (self.base / "Group_3" / "empty").mkdir()
        self.win.trash_empty(ops.find_empty_folders(self.base))
        self.assertFalse((self.base / "Group_3" / "empty").exists())
        self.assertEqual(self.trashed, [self.base / "Group_3" / "empty"])

    def test_flatten_single_image_folder_and_undo(self):
        self.make_png(self.base / "Group_2" / "one" / "o.png")
        self.win.open_folder(self.base / "Group_2" / "one")
        self.win.flatten(ops.find_single_image_folders(self.base))
        self.assertTrue((self.base / "Group_2" / "o.png").exists())
        self.assertFalse((self.base / "Group_2" / "one").exists())
        self.assertEqual(self.win.docks, [])
        self.win.undo_last()
        self.assertTrue((self.base / "Group_2" / "one" / "o.png").exists())

    def test_cleanup_dialog_checks_all_by_default(self):
        dialog = self.ui.CleanupDialog(self.win, "t", ["a", "b", "c"])
        self.assertEqual(dialog.checked(), [0, 1, 2])
        dialog.set_all(False)
        self.assertEqual(dialog.checked(), [])
        self.assertIn("clean_empty", self.win.acts)
        self.assertIn("flatten_single", self.win.acts)
        dialog.deleteLater()

    def test_view_actions_toggle(self):
        self.win.acts["tree_mode"].trigger()
        self.assertFalse(self.win.tree.thumb_mode)
        pane = self.win.open_folder(self.base / "Group_1").pane
        self.win.acts["dock_mode"].trigger()
        self.assertTrue(pane.is_single())

    def test_actions_need_base(self):
        empty = self.new_window(self.root / "other.json")
        self.assertIsNone(empty.base)
        self.assertFalse(empty.acts["refresh"].isEnabled())
        self.assertTrue(empty.acts["pick_base"].isEnabled())
        self.assertTrue(self.win.acts["refresh"].isEnabled())

    def close_window(self, win):
        from PyQt5.QtCore import QThreadPool

        win.close()
        win.deleteLater()
        QThreadPool.globalInstance().waitForDone()
        self.app.processEvents()

    def tree_rows(self):
        tree = self.win.tree
        return [(tree.topLevelItem(i).text(0), tree.topLevelItem(i).text(1)) for i in range(tree.topLevelItemCount())]

    def make_png(self, path: Path):
        from PyQt5.QtGui import QColor, QImage

        image = QImage(8, 8, QImage.Format_RGB32)
        image.fill(QColor("red"))
        path.parent.mkdir(parents=True, exist_ok=True)
        self.assertTrue(image.save(str(path)))

    def test_tree_shows_root_images_and_nested_folders(self):
        self.make_png(self.base / "root.png")
        self.make_png(self.base / "Group_1" / "sub" / "s.png")
        self.win.refresh_all()
        rows = self.tree_rows()
        self.assertEqual(rows[0], ("Group_1", "2 (+1)"))
        self.assertEqual(rows[-1][0], "root.png")
        top = self.win.tree.topLevelItem(0)
        top.setExpanded(True)
        self.assertEqual([top.child(i).text(0) for i in range(top.childCount())], ["sub", "g1_1.png", "g1_2.png"])
        top.child(0).setExpanded(True)
        self.win.refresh_all()
        top = self.win.tree.topLevelItem(0)
        self.assertTrue(top.isExpanded())
        self.assertTrue(top.child(0).isExpanded())
        self.assertEqual(top.child(0).child(0).text(0), "s.png")

    def test_double_click_root_image_opens_base(self):
        self.make_png(self.base / "root.png")
        self.win.refresh_all()
        tree = self.win.tree
        tree._double_clicked(tree.topLevelItem(tree.topLevelItemCount() - 1), 0)
        self.assertEqual(self.win.active.pane.folder, self.base)
        self.assertEqual(self.win.active.pane.current_path().name, "root.png")

    def test_split_in_nested_folder_creates_sibling(self):
        self.make_png(self.base / "Group_1" / "sub" / "s.png")
        pane = self.win.open_folder(self.base / "Group_1" / "sub").pane
        pane.grid.selectAll()
        self.assertEqual(self.win.parent_for(pane.folder), self.base / "Group_1")
        self.assertEqual(self.win.parent_for(self.base), self.base)
        self.win.split(pane, "sub_2")
        self.assertTrue((self.base / "Group_1" / "sub_2" / "s.png").exists())

    def test_suggest_name_uses_template_when_set(self):
        self.assertEqual(self.win.suggest_name(self.base, "Group_1"), "Group_12")
        self.win.settings["folder_template"] = [{"tag": "text", "value": "Set"}, {"tag": "num", "width": 2}]
        self.assertEqual(self.win.suggest_name(self.base, "Group_1"), "Set_01")

    def test_merge_refuses_different_parents(self):
        self.make_png(self.base / "Group_1" / "sub" / "s.png")
        self.win.merge([self.base / "Group_1" / "sub", self.base / "Group_2"])
        self.assertTrue((self.base / "Group_1" / "sub" / "s.png").exists())
        self.assertEqual(self.win.undo_stack, [])

    def test_transfer_dialog_lists_all_levels(self):
        (self.base / "Group_1" / "sub").mkdir()
        dialog = self.ui.TransferDialog(self.win, [self.base / "Group_2" / "g2_1.png"], self.base / "Group_2", "move")
        texts = [dialog.list.item(i).text() for i in range(dialog.list.count())]
        self.assertTrue(texts[0].startswith("(folder chính)"))
        self.assertTrue(texts[1].startswith("Group_1  "))
        self.assertTrue(texts[2].startswith(str(Path("Group_1") / "sub")))
        dialog.deleteLater()

    def test_tree_lists_folders_in_natural_order_with_counts(self):
        self.assertEqual(
            self.tree_rows(),
            [("Group_1", "2"), ("Group_2", "2"), ("Group_3", "2"), ("Group_10", "2"), ("Group_11", "2")],
        )

    def test_fifth_folder_replaces_active_dock(self):
        for n in (1, 2, 3, 10):
            self.win.open_folder(self.base / f"Group_{n}")
        self.assertEqual(len(self.win.docks), 4)
        second = self.win.docks[1]
        self.win.set_active(second)
        self.win.open_folder(self.base / "Group_11")
        self.assertEqual(len(self.win.docks), 4)
        self.assertEqual(second.pane.folder, self.base / "Group_11")
        self.win.open_folder(self.base / "Group_1")
        self.assertEqual(len(self.win.docks), 4)
        self.assertIs(self.win.active, self.win.docks[0])

    def test_pane_switches_single_and_grid(self):
        pane = self.win.open_folder(self.base / "Group_1").pane
        self.assertEqual([p.name for p in pane.paths], ["g1_1.png", "g1_2.png"])
        pane.show_single(1)
        self.assertTrue(pane.is_single())
        self.assertEqual(pane.current_path().name, "g1_2.png")
        pane.step(1)
        self.assertEqual(pane.current_path().name, "g1_1.png")
        pane.show_grid()
        self.assertFalse(pane.is_single())

    def test_transfer_and_undo_refresh_tree_and_docks(self):
        pane = self.win.open_folder(self.base / "Group_2").pane
        self.win.request_transfer([self.base / "Group_1" / "g1_1.png"], self.base / "Group_2", "move")
        self.assertEqual(self.tree_rows()[:2], [("Group_1", "1"), ("Group_2", "3")])
        self.assertEqual(len(pane.paths), 3)
        self.win.undo_last()
        self.assertEqual(self.tree_rows()[:2], [("Group_1", "2"), ("Group_2", "2")])
        self.assertEqual(len(pane.paths), 2)

    def test_same_folder_drop_is_refused(self):
        self.win.request_transfer([self.base / "Group_1" / "g1_1.png"], self.base / "Group_1", "move")
        self.assertEqual(self.win.undo_stack, [])

    def test_base_folder_is_remembered(self):
        self.assertEqual(ops.load_settings(self.settings_file)["last_base"], str(self.base))
        again = self.new_window()
        self.assertEqual(again.base, self.base)


if __name__ == "__main__":
    unittest.main()
