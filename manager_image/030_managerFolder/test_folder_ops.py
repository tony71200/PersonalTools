import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
