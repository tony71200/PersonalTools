# Manager Folder v3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tạo app PyQt5 độc lập `manager_image/030_managerFolder/manager_folder3.py`. App có cây folder (đếm ảnh, xem dạng thumb hoặc tên, sắp theo số tự nhiên), tối đa 4 docker ảnh (chế độ lưới và ảnh đơn), kéo thả move/copy, dialog Copy/Move, split, merge, Thùng rác và undo.

**Architecture:** Toàn bộ logic file nằm trong `folder_ops.py`, chỉ import `QtCore` để dùng `QFile`, và được test bằng `unittest` trên thư mục tạm. Mọi thao tác chuyển file đi qua một hàm `transfer()` duy nhất. Giao diện nằm trong `manager_folder3.py`: một `QMainWindow` có `QSplitter` chia hai bên. Bên trái là cây folder, bên phải là một `QMainWindow` con chứa tối đa 4 `QDockWidget`. Thumbnail được tải ở nền bằng `QThreadPool` và có cache LRU.

**Tech Stack:** Python 3.13, PyQt5 5.15, `unittest`. Không có thư viện nào khác.

**Spec:** `docs/superpowers/specs/2026-12-01-manager-folder-v3-design.md`

## Global Constraints

- Mọi file mới nằm trong `manager_image/030_managerFolder/`. Không import gì từ `000_images_studio` hay các thư mục khác của repo.
- Thư viện ngoài duy nhất là `PyQt5>=5.15`. Không dùng `natsort`, `send2trash` hay `pytest`.
- Đuôi ảnh: `.jpg .jpeg .png .bmp .gif .webp`, không phân biệt hoa/thường.
- Không xóa vĩnh viễn file nào. Xóa luôn đi qua `folder_ops.trash()` (`QFile.moveToTrash`). Ngoại lệ duy nhất là `rmdir` một folder đã rỗng.
- Mọi danh sách folder và ảnh hiển thị ra đều sắp bằng `natural_key`.
- Chữ trên giao diện bằng tiếng Việt, đúng như các chuỗi trong plan.
- Chạy test: `cd manager_image/030_managerFolder` rồi `python -m unittest test_folder_ops -v`.
- Test không được đưa file thật vào Thùng rác. `TempDirTest` thay `ops.trash` bằng hàm giả.
- Commit message kết thúc bằng dòng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## File Structure

| File | Trách nhiệm |
|---|---|
| `manager_image/030_managerFolder/folder_ops.py` | Liệt kê và sắp xếp, nhóm file, tên folder, `transfer`, `undo`, `merge_folders`, `trash_files`, `create_folder`, settings |
| `manager_image/030_managerFolder/manager_folder3.py` | Giao diện: `ThumbLoader`, `FolderTree`, `GridView`, `SingleView`, `FolderPane`, `ImageDock`, `DockHost`, `NameDialog`, `TransferDialog`, `MainWindow` |
| `manager_image/030_managerFolder/test_folder_ops.py` | Test cho `folder_ops` và smoke test giao diện |
| `manager_image/030_managerFolder/MacOS.qss` | Bản copy của `manager_image/MacOS.qss` |
| `manager_image/030_managerFolder/requirements.txt` | `PyQt5>=5.15` |
| `manager_image/030_managerFolder/README.md` | Cài, chạy, test, phím tắt, checklist kiểm tra tay |

---

### Task 1: Liệt kê, sắp xếp số tự nhiên và nhóm file

**Files:**
- Create: `manager_image/030_managerFolder/folder_ops.py`
- Create: `manager_image/030_managerFolder/test_folder_ops.py`

**Interfaces:**
- Produces:
  - `IMAGE_EXTS: set[str]`
  - `is_image(path: Path) -> bool`
  - `natural_key(name: str) -> list`
  - `same_path(a: Path, b: Path) -> bool`
  - `list_subfolders(base: Path) -> list[Path]`
  - `list_images(folder: Path) -> list[Path]`
  - `count_images(folder: Path) -> int`
  - `count_files(folder: Path) -> int`
  - `file_group(path: Path) -> list[Path]`
  - `trash(path: Path) -> None`, báo lỗi bằng `OSError`
  - Trong file test: `make(path, content=b"x") -> Path` và lớp `TempDirTest` có `self.root`, `self.trashed`, cùng `ops.trash` đã được thay bằng hàm giả.

- [ ] **Step 1: Viết test hỏng**

Tạo `manager_image/030_managerFolder/test_folder_ops.py`:

```python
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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `cd manager_image/030_managerFolder` rồi `python -m unittest test_folder_ops -v`
Expected: ERROR `ModuleNotFoundError: No module named 'folder_ops'`

- [ ] **Step 3: Viết code tối thiểu**

Tạo `manager_image/030_managerFolder/folder_ops.py`:

```python
"""Logic không dùng widget của Manager Folder v3: sắp xếp, tên folder, chuyển file, undo, settings."""
from __future__ import annotations

import os
import re
from pathlib import Path

from PyQt5.QtCore import QFile

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"}


def is_image(path: Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTS


def natural_key(name: str) -> list:
    # re.split với nhóm bắt luôn xen kẽ chữ (chỉ số chẵn) và số (chỉ số lẻ), nên các phần tử luôn so được.
    return [int(part) if i % 2 else part.lower() for i, part in enumerate(re.split(r"(\d+)", name))]


def same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def list_subfolders(base: Path) -> list[Path]:
    with os.scandir(base) as entries:
        folders = [Path(e.path) for e in entries if e.is_dir()]
    return sorted(folders, key=lambda p: natural_key(p.name))


def list_images(folder: Path) -> list[Path]:
    with os.scandir(folder) as entries:
        images = [Path(e.path) for e in entries if e.is_file() and is_image(Path(e.name))]
    return sorted(images, key=lambda p: natural_key(p.name))


def count_images(folder: Path) -> int:
    try:
        with os.scandir(folder) as entries:
            return sum(1 for e in entries if e.is_file() and is_image(Path(e.name)))
    except OSError:
        return 0


def count_files(folder: Path) -> int:
    try:
        with os.scandir(folder) as entries:
            return sum(1 for e in entries if e.is_file())
    except OSError:
        return 0


def file_group(path: Path) -> list[Path]:
    """Ảnh và các file đi kèm: mọi file thường cùng folder có cùng stem."""
    path = Path(path)
    with os.scandir(path.parent) as entries:
        files = [Path(e.path) for e in entries if e.is_file() and Path(e.name).stem == path.stem]
    return sorted(files, key=lambda p: natural_key(p.name))


def trash(path: Path) -> None:
    file = QFile(str(path))
    if not file.moveToTrash():
        raise OSError(f"{path}: {file.errorString()}")
```

- [ ] **Step 4: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 7 test, tất cả `ok`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add listing, natural sort and file groups for Manager Folder v3"
```

---

### Task 2: Tên folder, số cột lưới và tạo folder

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py` (thêm vào cuối file)
- Modify: `manager_image/030_managerFolder/test_folder_ops.py` (thêm class trước `if __name__ == "__main__":`)

**Interfaces:**
- Consumes: `natural_key`, `list_subfolders` (Task 1)
- Produces:
  - `parse_folder_name(name: str) -> tuple[str, int, int] | None`, trả về `(tiền_tố, số, độ_rộng)`
  - `format_folder_name(prefix: str, number: int, width: int) -> str`
  - `next_folder_name(base: Path, sample: str) -> str`
  - `merge_target(folders: list[Path]) -> Path | None`
  - `grid_columns(width: int) -> int`
  - `create_folder(base: Path, name: str) -> Path`, báo lỗi `ValueError` khi tên sai hoặc đã có

- [ ] **Step 1: Viết test hỏng**

Thêm vào `test_folder_ops.py`, ngay trước `if __name__ == "__main__":`:

```python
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
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `python -m unittest test_folder_ops -v`
Expected: 6 test mới ERROR, `AttributeError: module 'folder_ops' has no attribute 'parse_folder_name'` (hoặc tên hàm tương ứng).

- [ ] **Step 3: Viết code tối thiểu**

Thêm vào cuối `folder_ops.py`:

```python
def parse_folder_name(name: str) -> tuple[str, int, int] | None:
    """`Group_12` -> ("Group", 12, 2); `007` -> ("", 7, 3); tên không có số -> None."""
    match = re.fullmatch(r"(.+)_(\d+)", name)
    if match:
        return match.group(1), int(match.group(2)), len(match.group(2))
    if re.fullmatch(r"\d+", name):
        return "", int(name), len(name)
    return None


def format_folder_name(prefix: str, number: int, width: int) -> str:
    digits = str(number).zfill(width)
    return f"{prefix}_{digits}" if prefix else digits


def next_folder_name(base: Path, sample: str) -> str:
    """Số lớn nhất + 1 trong các folder cùng tiền tố với `sample`, giữ độ rộng số của `sample`."""
    parsed = parse_folder_name(sample)
    prefix, width = (parsed[0], parsed[2]) if parsed else (sample, 1)
    numbers = [
        p[1]
        for folder in list_subfolders(base)
        if (p := parse_folder_name(folder.name)) and p[0] == prefix
    ]
    return format_folder_name(prefix, max(numbers, default=0) + 1, width)


def merge_target(folders: list[Path]) -> Path | None:
    numbered = [
        (p[1], natural_key(f.name), f)
        for f in folders
        if (p := parse_folder_name(f.name))
    ]
    return min(numbered)[2] if numbered else None


def grid_columns(width: int) -> int:
    return max(1, min(3, width // 400))


_BAD_CHARS = set('<>:"/\\|?*')


def create_folder(base: Path, name: str) -> Path:
    name = name.strip()
    if (
        not name
        or name in (".", "..")
        or name.endswith((".", " "))
        or any(c in _BAD_CHARS or ord(c) < 32 for c in name)
    ):
        raise ValueError(f"Tên folder không hợp lệ: {name!r}")
    folder = Path(base) / name
    if os.path.lexists(folder):
        raise ValueError(f"{name} đã tồn tại.")
    folder.mkdir()
    return folder
```

- [ ] **Step 4: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 13 test, tất cả `ok`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add folder naming, grid columns and create_folder"
```

---

### Task 3: `transfer` (move/copy, file đi kèm, chống trùng) và `trash_files`

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`
- Modify: `manager_image/030_managerFolder/test_folder_ops.py`

**Interfaces:**
- Consumes: `file_group`, `same_path`, `is_image`, `trash` (Task 1)
- Produces:
  - `Report` (dataclass) có các field:
    - `mode: str`
    - `dest: Path`
    - `done: list[tuple[Path, Path]]`, mỗi phần tử là (nguồn, đích thật)
    - `renamed: list[tuple[str, str]]`, mỗi phần tử là (tên cũ, tên mới)
    - `identical: list[Path]`, là file nguồn bị bỏ qua
    - `same_folder: list[Path]`
    - `errors: list[str]`
  - `transfer(files, dest: Path, mode: str) -> Report`, với `mode` là `"move"` hoặc `"copy"`
  - `trash_files(files) -> tuple[int, list[str]]`, trả về (số file đã vào Thùng rác, lỗi)

- [ ] **Step 1: Viết test hỏng**

Thêm vào `test_folder_ops.py` trước `if __name__ == "__main__":`:

```python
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
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `python -m unittest test_folder_ops -v`
Expected: 10 test mới ERROR, `AttributeError: module 'folder_ops' has no attribute 'transfer'` (hoặc `trash_files`).

- [ ] **Step 3: Viết code tối thiểu**

Trong `folder_ops.py`, thay 3 dòng `import os` / `import re` / `from pathlib import Path` (giữ nguyên `from __future__ import annotations` ở trên và `from PyQt5.QtCore import QFile` ở dưới) bằng:

```python
import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
```

Thêm vào cuối `folder_ops.py`:

```python
@dataclass
class Report:
    mode: str
    dest: Path
    done: list[tuple[Path, Path]] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)
    identical: list[Path] = field(default_factory=list)
    same_folder: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _groups(files, errors: list[str]) -> list[list[Path]]:
    """Gom file đã chọn thành nhóm (ảnh + file đi kèm), mỗi nhóm một lần."""
    seen, groups = set(), []
    for path in map(Path, files):
        key = (os.path.normcase(os.path.abspath(path.parent)), path.stem)
        if key in seen:
            continue
        seen.add(key)
        if not path.is_file():
            errors.append(f"{path}: không tồn tại.")
            continue
        groups.append(file_group(path))
    return groups


def _sha1(path: Path) -> str:
    digest = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def same_content(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and _sha1(a) == _sha1(b)


def _qfile_op(source: Path, target: Path, mode: str) -> tuple[bool, str]:
    file = QFile(str(source))
    ok = file.rename(str(target)) if mode == "move" else file.copy(str(target))
    return ok, file.errorString()


def transfer(files, dest: Path, mode: str) -> Report:
    if mode not in ("move", "copy"):
        raise ValueError(mode)
    dest = Path(dest)
    report = Report(mode, dest)
    for group in _groups(files, report.errors):
        if same_path(group[0].parent, dest):
            report.same_folder.extend(group)
            continue
        pending = []
        for source in group:
            target = dest / source.name
            try:
                if target.exists() and same_content(source, target):
                    report.identical.append(source)
                    if mode == "move":
                        trash(source)
                    continue
            except OSError as e:
                report.errors.append(f"{source}: {e}")
                continue
            pending.append(source)

        stem = group[0].stem
        names = {s: s.name for s in pending}
        if any((dest / s.name).exists() for s in pending):
            k = 1
            while any((dest / f"{stem}_{k}{s.suffix}").exists() for s in group):
                k += 1
            names = {s: f"{stem}_{k}{s.suffix}" for s in pending}

        for source in pending:
            target = dest / names[source]
            ok, error = _qfile_op(source, target, mode)
            if not ok:
                report.errors.append(f"{source} → {target}: {error}")
                continue
            report.done.append((source, target))
            if target.name != source.name:
                report.renamed.append((source.name, target.name))
    return report


def trash_files(files) -> tuple[int, list[str]]:
    errors: list[str] = []
    count = 0
    for group in _groups(files, errors):
        for path in group:
            try:
                trash(path)
                count += 1
            except OSError as e:
                errors.append(str(e))
    return count, errors
```

- [ ] **Step 4: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 23 test, tất cả `ok`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add transfer with companions, duplicate checks and trash_files"
```

---

### Task 4: Undo

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`
- Modify: `manager_image/030_managerFolder/test_folder_ops.py`

**Interfaces:**
- Consumes: `Report`, `transfer`, `_qfile_op`, `trash` (Task 1, 3)
- Produces: `undo(report: Report) -> list[str]`, trả về các dòng báo file không hoàn tác được

- [ ] **Step 1: Viết test hỏng**

Thêm vào `test_folder_ops.py` trước `if __name__ == "__main__":`:

```python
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
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `python -m unittest test_folder_ops -v`
Expected: 4 test mới ERROR, `AttributeError: module 'folder_ops' has no attribute 'undo'`.

- [ ] **Step 3: Viết code tối thiểu**

Thêm vào cuối `folder_ops.py`:

```python
def undo(report: Report) -> list[str]:
    """Move: chuyển ngược về chỗ cũ (không ghi đè). Copy: đưa bản copy vào Thùng rác."""
    problems = []
    for source, target in reversed(report.done):
        if report.mode == "copy":
            try:
                trash(target)
            except OSError as e:
                problems.append(str(e))
            continue
        if os.path.lexists(source):
            problems.append(f"{source.name}: chỗ cũ đã có file khác, bỏ qua.")
            continue
        source.parent.mkdir(parents=True, exist_ok=True)
        ok, error = _qfile_op(target, source, "move")
        if not ok:
            problems.append(f"{target} → {source}: {error}")
    return problems
```

- [ ] **Step 4: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 27 test, tất cả `ok`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add undo for transfers"
```

---

### Task 5: Merge folder

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`
- Modify: `manager_image/030_managerFolder/test_folder_ops.py`

**Interfaces:**
- Consumes: `transfer`, `Report`, `natural_key`, `undo` (Task 1, 3, 4)
- Produces:
  - `MergeResult` (dataclass) có các field:
    - `report: Report`
    - `removed: list[Path]`
    - `leftovers: dict[Path, list[str]]`, ánh xạ folder → tên các mục còn sót
  - `merge_folders(target: Path, sources: list[Path]) -> MergeResult`

- [ ] **Step 1: Viết test hỏng**

Thêm vào `test_folder_ops.py` trước `if __name__ == "__main__":`:

```python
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
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `python -m unittest test_folder_ops -v`
Expected: 4 test mới ERROR, `AttributeError: module 'folder_ops' has no attribute 'merge_folders'`.

- [ ] **Step 3: Viết code tối thiểu**

Thêm vào cuối `folder_ops.py`:

```python
@dataclass
class MergeResult:
    report: Report
    removed: list[Path] = field(default_factory=list)
    leftovers: dict[Path, list[str]] = field(default_factory=dict)


def merge_folders(target: Path, sources: list[Path]) -> MergeResult:
    """Chuyển mọi file của `sources` vào `target`, xóa folder nguồn đã rỗng, báo folder còn sót."""
    sources = [s for s in sources if not same_path(s, target)]
    files = []
    for source in sources:
        with os.scandir(source) as entries:
            files += sorted((Path(e.path) for e in entries if e.is_file()), key=lambda p: natural_key(p.name))
    result = MergeResult(transfer(files, target, "move"))
    for source in sources:
        rest = sorted(os.listdir(source), key=natural_key)
        if rest:
            result.leftovers[source] = rest
        else:
            source.rmdir()
            result.removed.append(source)
    return result
```

- [ ] **Step 4: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 31 test, tất cả `ok`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add merge_folders"
```

---

### Task 6: Settings JSON

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`
- Modify: `manager_image/030_managerFolder/test_folder_ops.py`

**Interfaces:**
- Produces:
  - `settings_path() -> Path`
  - `load_settings(path: Path | None = None) -> dict`, không bao giờ báo lỗi
  - `save_settings(data: dict, path: Path | None = None) -> None`, có thể báo `OSError`

- [ ] **Step 1: Viết test hỏng**

Thêm vào `test_folder_ops.py` trước `if __name__ == "__main__":`:

```python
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
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `python -m unittest test_folder_ops -v`
Expected: 4 test mới ERROR, `AttributeError: module 'folder_ops' has no attribute 'settings_path'`.

- [ ] **Step 3: Viết code tối thiểu**

Thêm `import json` và `import tempfile` vào khối import đầu `folder_ops.py`. Khối import khi đó là:

```python
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PyQt5.QtCore import QFile
```

Thêm vào cuối `folder_ops.py`:

```python
def settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "ManagerFolder3" / "settings.json"
    return Path.home() / ".manager_folder3" / "settings.json"


def load_settings(path: Path | None = None) -> dict:
    path = path or settings_path()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(data: dict, path: Path | None = None) -> None:
    path = Path(path or settings_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
```

- [ ] **Step 4: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 35 test, tất cả `ok`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add JSON settings for Manager Folder v3"
```

---

### Task 7: Giao diện `manager_folder3.py`

**Files:**
- Create: `manager_image/030_managerFolder/manager_folder3.py`
- Create: `manager_image/030_managerFolder/MacOS.qss` (copy từ `manager_image/MacOS.qss`)
- Modify: `manager_image/030_managerFolder/test_folder_ops.py`

**Interfaces:**
- Consumes: mọi hàm của `folder_ops` ở Task 1–6.
- Produces (dùng trong smoke test và README):
  - `MainWindow(settings_file: Path | None = None)` có các thành phần:
    - `base: Path | None`
    - `tree: FolderTree`
    - `docks: list[ImageDock]`
    - `active: ImageDock | None`
    - `undo_stack: list[Report]`
  - Các method của `MainWindow`:
    - `set_base(folder)`
    - `open_folder(folder) -> ImageDock`
    - `set_active(dock)`
    - `refresh_all()`
    - `request_transfer(paths, dest, mode, confirm=True)`
    - `undo_last()`
    - `split(pane)`
    - `merge(folders)`
    - `delete_paths(paths)`
  - `ImageDock.pane: FolderPane`
  - Các thành phần và method của `FolderPane`:
    - `folder`, `paths`, `index`
    - `is_single()`, `show_single(index=None)`, `show_grid()`, `step(delta)`
    - `current_path()`, `selected_paths()`, `reload()`

Ghi chú thiết kế cho người làm task này:
- Thả file (drop) luôn được dời ra ngoài bằng `QTimer.singleShot(0, ...)`, vì mở `QMessageBox` ngay trong `dropEvent` trên Windows dễ treo vòng kéo thả OLE.
- Slot nối với `loader.ready` phải là **method gắn với đối tượng** (bound method), không dùng lambda. Khi docker bị xóa, PyQt tự ngắt kết nối nên không gọi vào object C++ đã chết.
- Placeholder trong `DockHost` được ẩn khi có docker. Widget trung tâm bị ẩn thì các docker chiếm hết chỗ.

- [ ] **Step 1: Viết smoke test hỏng**

Thêm vào `test_folder_ops.py` trước `if __name__ == "__main__":`:

```python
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
                self.assertTrue(image.save(str(folder / f"img_{k}.png")))
        self.settings_file = self.root / "settings.json"
        self.win = self.new_window()
        self.win.set_base(self.base)

    def new_window(self):
        win = self.ui.MainWindow(settings_file=self.settings_file)
        self.addCleanup(self.close_window, win)
        return win

    def close_window(self, win):
        from PyQt5.QtCore import QThreadPool

        win.close()
        win.deleteLater()
        QThreadPool.globalInstance().waitForDone()
        self.app.processEvents()

    def tree_rows(self):
        tree = self.win.tree
        return [(tree.topLevelItem(i).text(0), tree.topLevelItem(i).text(1)) for i in range(tree.topLevelItemCount())]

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
        self.assertEqual([p.name for p in pane.paths], ["img_1.png", "img_2.png"])
        pane.show_single(1)
        self.assertTrue(pane.is_single())
        self.assertEqual(pane.current_path().name, "img_2.png")
        pane.step(1)
        self.assertEqual(pane.current_path().name, "img_1.png")
        pane.show_grid()
        self.assertFalse(pane.is_single())

    def test_transfer_and_undo_refresh_tree_and_docks(self):
        pane = self.win.open_folder(self.base / "Group_2").pane
        self.win.request_transfer([self.base / "Group_1" / "img_1.png"], self.base / "Group_2", "move")
        self.assertEqual(self.tree_rows()[:2], [("Group_1", "1"), ("Group_2", "3")])
        self.assertEqual(len(pane.paths), 3)
        self.win.undo_last()
        self.assertEqual(self.tree_rows()[:2], [("Group_1", "2"), ("Group_2", "2")])
        self.assertEqual(len(pane.paths), 2)

    def test_same_folder_drop_is_refused(self):
        self.win.request_transfer([self.base / "Group_1" / "img_1.png"], self.base / "Group_1", "move")
        self.assertEqual(self.win.undo_stack, [])

    def test_base_folder_is_remembered(self):
        self.assertEqual(ops.load_settings(self.settings_file)["last_base"], str(self.base))
        again = self.new_window()
        self.assertEqual(again.base, self.base)
```

- [ ] **Step 2: Chạy để thấy test hỏng**

Run: `python -m unittest test_folder_ops -v`
Expected: 6 test `UiSmokeTest` ERROR, `ModuleNotFoundError: No module named 'manager_folder3'`.

- [ ] **Step 3: Copy stylesheet**

Run (từ gốc repo): `cp manager_image/MacOS.qss manager_image/030_managerFolder/MacOS.qss`

- [ ] **Step 4: Viết `manager_folder3.py`**

Tạo `manager_image/030_managerFolder/manager_folder3.py`:

```python
"""Manager Folder v3: cây folder, tối đa 4 docker ảnh, kéo thả move/copy, split/merge, Thùng rác, undo.

Chạy: python manager_folder3.py
"""
from __future__ import annotations

import sys
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QByteArray, QMimeData, QObject, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QDrag, QIcon, QImage, QImageReader, QPainter, QPalette, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView, QAction, QApplication, QDialog, QDialogButtonBox, QDockWidget, QFileDialog, QFrame,
    QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
    QStackedWidget, QStyle, QStyledItemDelegate, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

import folder_ops as ops

APP_DIR = Path(__file__).resolve().parent
MIME_FILES = "application/x-mf3-files"
MIME_FOLDERS = "application/x-mf3-folders"
MAX_DOCKS = 4
CONFIRM_AT = 20
GRID_GAP = 8
TREE_THUMB = 48
CACHE_LIMIT = 300  # ponytail: LRU theo số ảnh, đổi sang giới hạn theo byte nếu tốn RAM
PATH_ROLE = Qt.UserRole
KIND_ROLE = Qt.UserRole + 1
LOADED_ROLE = Qt.UserRole + 2


# ------------------------------ Tiện ích ------------------------------
def make_mime(kind: str, paths) -> QMimeData:
    mime = QMimeData()
    mime.setData(kind, "\n".join(str(p) for p in paths).encode("utf-8"))
    return mime


def read_mime(mime: QMimeData, kind: str) -> list[Path]:
    if not mime.hasFormat(kind):
        return []
    return [Path(s) for s in bytes(mime.data(kind)).decode("utf-8").split("\n") if s]


def size_bucket(size: int) -> int:
    return max(100, (size + 99) // 100 * 100)


def broken_pixmap(size: int) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(QColor("#888888"))
    painter = QPainter(pix)
    painter.setPen(Qt.white)
    painter.drawText(pix.rect(), Qt.AlignCenter, "Không đọc được")
    painter.end()
    return pix


def drop_mode(event) -> str:
    return "copy" if event.keyboardModifiers() & Qt.ControlModifier else "move"


def accept_drop(event, mode: str) -> None:
    event.setDropAction(Qt.CopyAction if mode == "copy" else Qt.MoveAction)
    event.accept()


def report_details(report: ops.Report) -> str:
    tail = " (file nguồn đã vào Thùng rác)" if report.mode == "move" else ""
    lines = [f"Đổi tên: {old} → {new}" for old, new in report.renamed]
    lines += [f"Trùng hệt, bỏ qua{tail}: {p.name}" for p in report.identical]
    lines += [f"Lỗi: {e}" for e in report.errors]
    more = f"\n… và {len(lines) - 40} dòng nữa" if len(lines) > 40 else ""
    return "\n".join(lines[:40]) + more


# ------------------------------ Tải thumbnail ở nền ------------------------------
class _LoadSignals(QObject):
    done = pyqtSignal(object, QImage)


class _LoadJob(QRunnable):
    def __init__(self, key, signals: _LoadSignals):
        super().__init__()
        self.key, self.signals = key, signals

    def run(self):
        path, _mtime, size = self.key
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        full = reader.size()
        if full.isValid():
            full.scale(size, size, Qt.KeepAspectRatio)
            reader.setScaledSize(full)
        self.signals.done.emit(self.key, reader.read())


class ThumbLoader(QObject):
    """get() trả pixmap nếu đã có trong cache, nếu chưa thì xếp job tải và trả None; tải xong thì phát ready(path, size)."""

    ready = pyqtSignal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache: OrderedDict = OrderedDict()
        self._pending: set = set()
        self._signals = _LoadSignals()
        self._signals.done.connect(self._on_done)

    def get(self, path: Path, size: int) -> QPixmap | None:
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            return None
        key = (str(path), mtime, size)
        pix = self._cache.get(key)
        if pix is not None:
            self._cache.move_to_end(key)
            return pix
        if key not in self._pending:
            self._pending.add(key)
            QThreadPool.globalInstance().start(_LoadJob(key, self._signals))
        return None

    def _on_done(self, key, image: QImage):
        self._pending.discard(key)
        self._cache[key] = QPixmap.fromImage(image) if not image.isNull() else broken_pixmap(key[2])
        while len(self._cache) > CACHE_LIMIT:
            self._cache.popitem(last=False)
        self.ready.emit(key[0], key[2])


# ------------------------------ Cây folder ------------------------------
class FolderTree(QTreeWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.thumb_mode = True
        self._thumb_items: dict[str, list[QTreeWidgetItem]] = {}
        self.setHeaderLabels(["Tên", "#Ảnh"])
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setIconSize(QSize(TREE_THUMB, TREE_THUMB))
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.itemExpanded.connect(self._load_children)
        self.itemDoubleClicked.connect(self._double_clicked)
        win.loader.ready.connect(self._thumb_ready)

    def populate(self):
        self.clear()
        self._thumb_items.clear()
        if self.win.base is None:
            return
        for folder in ops.list_subfolders(self.win.base):
            item = QTreeWidgetItem([folder.name, str(ops.count_images(folder))])
            item.setData(0, PATH_ROLE, str(folder))
            item.setData(0, KIND_ROLE, "folder")
            item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            self.addTopLevelItem(item)
        self.resizeColumnToContents(0)

    def refresh(self):
        tops = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        expanded = {item.data(0, PATH_ROLE) for item in tops if item.isExpanded()}
        self.populate()
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            if item.data(0, PATH_ROLE) in expanded:
                item.setExpanded(True)

    def set_thumb_mode(self, on: bool):
        self.thumb_mode = on
        self.setIconSize(QSize(TREE_THUMB, TREE_THUMB) if on else QSize(16, 16))
        for i in range(self.topLevelItemCount()):
            folder = self.topLevelItem(i)
            for j in range(folder.childCount()):
                self._apply_icon(folder.child(j))

    def _load_children(self, item: QTreeWidgetItem):
        if item.data(0, KIND_ROLE) != "folder" or item.data(0, LOADED_ROLE):
            return
        item.setData(0, LOADED_ROLE, True)
        for path in ops.list_images(Path(item.data(0, PATH_ROLE))):
            child = QTreeWidgetItem([path.name])
            child.setData(0, PATH_ROLE, str(path))
            child.setData(0, KIND_ROLE, "image")
            child.setToolTip(0, path.name)
            item.addChild(child)
            self._thumb_items.setdefault(str(path), []).append(child)
            self._apply_icon(child)

    def _apply_icon(self, child: QTreeWidgetItem):
        if not self.thumb_mode:
            child.setIcon(0, QIcon())
            return
        pix = self.win.loader.get(Path(child.data(0, PATH_ROLE)), TREE_THUMB)
        child.setIcon(0, QIcon(pix) if pix is not None else QIcon())

    def _thumb_ready(self, path: str, size: int):
        if size == TREE_THUMB and self.thumb_mode:
            for child in self._thumb_items.get(path, []):
                self._apply_icon(child)

    def selected_folders(self) -> list[Path]:
        return [Path(i.data(0, PATH_ROLE)) for i in self.selectedItems() if i.data(0, KIND_ROLE) == "folder"]

    def selected_images(self) -> list[Path]:
        return [Path(i.data(0, PATH_ROLE)) for i in self.selectedItems() if i.data(0, KIND_ROLE) == "image"]

    def _double_clicked(self, item: QTreeWidgetItem, _column: int):
        path = Path(item.data(0, PATH_ROLE))
        if item.data(0, KIND_ROLE) == "folder":
            self.win.open_folder(path)
        else:
            pane = self.win.open_folder(path.parent).pane
            if path in pane.paths:
                pane.show_single(pane.paths.index(path))

    def _menu(self, pos):
        item = self.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        if item.data(0, KIND_ROLE) == "folder":
            folders = self.selected_folders() or [Path(item.data(0, PATH_ROLE))]
            menu.addAction("Mở vào docker", lambda: [self.win.open_folder(f) for f in folders[:MAX_DOCKS]])
            if len(folders) >= 2:
                menu.addAction(f"Merge {len(folders)} folder", lambda: self.win.merge(folders))
            menu.addAction("Folder mới…", self.win.new_folder)
            menu.addSeparator()
            menu.addAction("Đưa vào Thùng rác", lambda: self.win.trash_folders(folders))
        else:
            images = self.selected_images()
            menu.addAction("Copy tới…", lambda: self.win.ask_transfer(images, "copy"))
            menu.addAction("Move tới…", lambda: self.win.ask_transfer(images, "move"))
            menu.addSeparator()
            menu.addAction("Đưa vào Thùng rác", lambda: self.win.delete_paths(images))
        menu.exec_(self.viewport().mapToGlobal(pos))

    # --- kéo thả ---
    def startDrag(self, _actions):
        images = self.selected_images()
        mime = make_mime(MIME_FILES, images) if images else make_mime(MIME_FOLDERS, self.selected_folders())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec_(Qt.CopyAction | Qt.MoveAction, Qt.MoveAction)

    def _drop_folder(self, event) -> Path | None:
        item = self.itemAt(event.pos())
        if item is None:
            return None
        if item.data(0, KIND_ROLE) == "image":
            item = item.parent()
        return Path(item.data(0, PATH_ROLE))

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME_FILES):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        paths = read_mime(event.mimeData(), MIME_FILES)
        folder = self._drop_folder(event)
        if not paths or folder is None or all(ops.same_path(p.parent, folder) for p in paths):
            event.ignore()
            return
        mode = drop_mode(event)
        accept_drop(event, mode)
        self.win.show_drag_hint(paths, folder, mode)

    def dropEvent(self, event):
        paths = read_mime(event.mimeData(), MIME_FILES)
        folder = self._drop_folder(event)
        if not paths or folder is None:
            event.ignore()
            return
        mode = drop_mode(event)
        accept_drop(event, mode)
        QTimer.singleShot(0, lambda: self.win.request_transfer(paths, folder, mode))


# ------------------------------ Docker ảnh ------------------------------
class GridDelegate(QStyledItemDelegate):
    def __init__(self, view: "GridView"):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def paint(self, painter, option, index):
        painter.save()
        selected = bool(option.state & QStyle.State_Selected)
        if selected:
            painter.fillRect(option.rect, option.palette.highlight())
        half = GRID_GAP // 2
        box = option.rect.adjusted(half, half, -half, -half)
        text_h = option.fontMetrics.height() + 4
        img_rect = QRect(box.x(), box.y(), box.width(), box.height() - text_h)
        pix = self.view.pane.win.loader.get(Path(index.data(PATH_ROLE)), size_bucket(img_rect.width()))
        if pix is None:
            painter.fillRect(img_rect, option.palette.alternateBase())
        else:
            scaled = pix.scaled(img_rect.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter.drawPixmap(
                img_rect.x() + (img_rect.width() - scaled.width()) // 2,
                img_rect.y() + (img_rect.height() - scaled.height()) // 2,
                scaled,
            )
        name = option.fontMetrics.elidedText(index.data(Qt.DisplayRole) or "", Qt.ElideMiddle, box.width())
        painter.setPen(option.palette.color(QPalette.HighlightedText if selected else QPalette.Text))
        painter.drawText(QRect(box.x(), img_rect.bottom() + 2, box.width(), text_h), Qt.AlignHCenter | Qt.AlignTop, name)
        painter.restore()


class GridView(QListWidget):
    def __init__(self, pane: "FolderPane"):
        super().__init__(pane)
        self.pane = pane
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setUniformItemSizes(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)  # bề ngang không nhảy khi thanh cuộn hiện/ẩn
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setItemDelegate(GridDelegate(self))
        self.itemDoubleClicked.connect(self._open_single)
        pane.win.loader.ready.connect(self._on_thumb)
        self._relayout()

    def _open_single(self, item):
        self.pane.show_single(self.row(item))

    def _on_thumb(self, _path, _size):
        self.viewport().update()

    def _relayout(self):
        width = self.viewport().width()
        cell = max(100, width // ops.grid_columns(width))
        text_h = self.fontMetrics().height() + 4
        self.setGridSize(QSize(cell, cell + text_h))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()

    def startDrag(self, _actions):
        self.pane.start_drag(self.pane.selected_paths())

    def dragEnterEvent(self, event):
        self.pane.drag_event(event)

    def dragMoveEvent(self, event):
        self.pane.drag_event(event)

    def dragLeaveEvent(self, _event):
        self.pane.set_highlight(False)

    def dropEvent(self, event):
        self.pane.drag_event(event, drop=True)

    def contextMenuEvent(self, event):
        self.pane.show_menu(event.globalPos())


class SingleView(QGraphicsView):
    zoomChanged = pyqtSignal(int)

    def __init__(self, pane: "FolderPane"):
        super().__init__(pane)
        self.pane = pane
        self.setScene(QGraphicsScene(self))
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.item)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self._fit = True
        self._press = None
        self.btn_prev = self._nav_button("◀", -1)
        self.btn_next = self._nav_button("▶", 1)

    def _nav_button(self, text: str, step: int) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setFixedSize(36, 36)
        button.setFocusPolicy(Qt.NoFocus)
        button.setStyleSheet("QToolButton{background:rgba(0,0,0,40%);color:white;border-radius:18px;}")
        button.clicked.connect(lambda: self.pane.step(step))
        return button

    def set_image(self, path: Path):
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        pix = QPixmap.fromImage(image) if not image.isNull() else broken_pixmap(400)
        self.item.setPixmap(pix)
        self.scene().setSceneRect(self.item.boundingRect())
        self.fit()

    def zoom(self) -> int:
        return round(self.transform().m11() * 100)

    def fit(self):
        self._fit = True
        self.setDragMode(QGraphicsView.NoDrag)
        if not self.item.pixmap().isNull():
            self.fitInView(self.item, Qt.KeepAspectRatio)
        self.zoomChanged.emit(self.zoom())

    def zoom_by(self, factor: float):
        current = self.transform().m11()
        target = min(16.0, max(0.05, current * factor))
        self._fit = False
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.scale(target / current, target / current)
        self.zoomChanged.emit(self.zoom())

    def actual_size(self):
        self._fit = False
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.resetTransform()
        self.zoomChanged.emit(100)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return super().wheelEvent(event)
        self.zoom_by(1.25 if delta > 0 else 0.8)
        event.accept()

    def mouseDoubleClickEvent(self, _event):
        if self._fit:
            self.actual_size()
        else:
            self.fit()

    def mousePressEvent(self, event):
        self._press = event.pos() if self._fit and event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        # Ở fit thì kéo chuột là kéo ảnh sang nơi khác; khi đã zoom thì ScrollHandDrag lo phần pan.
        if self._press is not None and (event.pos() - self._press).manhattanLength() >= QApplication.startDragDistance():
            self._press = None
            current = self.pane.current_path()
            if current:
                self.pane.start_drag([current])
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.pane.step(-1 if event.key() == Qt.Key_Left else 1)
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit:
            self.fit()
        y = (self.height() - 36) // 2
        self.btn_prev.move(8, y)
        self.btn_next.move(self.width() - 44, y)

    def dragEnterEvent(self, event):
        self.pane.drag_event(event)

    def dragMoveEvent(self, event):
        self.pane.drag_event(event)

    def dragLeaveEvent(self, _event):
        self.pane.set_highlight(False)

    def dropEvent(self, event):
        self.pane.drag_event(event, drop=True)

    def contextMenuEvent(self, event):
        self.pane.show_menu(event.globalPos())


class FolderPane(QFrame):
    """Nội dung một docker: 1 folder, chuyển qua lại giữa lưới và ảnh đơn."""

    def __init__(self, win: "MainWindow", dock: "ImageDock"):
        super().__init__(dock)
        self.win, self.dock = win, dock
        self.folder: Path | None = None
        self.paths: list[Path] = []
        self.index = -1
        self._highlight = False
        self.setObjectName("pane")

        self.btn_mode = QToolButton()
        self.btn_mode.clicked.connect(self.toggle_mode)
        self.lbl_info = QLabel()
        self.btn_out = QToolButton(text="−")
        self.btn_fit = QToolButton(text="Fit")
        self.btn_in = QToolButton(text="+")
        self.lbl_zoom = QLabel()
        self.grid = GridView(self)
        self.single = SingleView(self)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.grid)
        self.stack.addWidget(self.single)
        self.btn_out.clicked.connect(lambda: self.single.zoom_by(0.8))
        self.btn_in.clicked.connect(lambda: self.single.zoom_by(1.25))
        self.btn_fit.clicked.connect(self.single.fit)
        self.single.zoomChanged.connect(lambda z: self.lbl_zoom.setText(f"{z}%"))

        header = QHBoxLayout()
        header.addWidget(self.btn_mode)
        header.addWidget(self.lbl_info, 1)
        for widget in (self.btn_out, self.btn_fit, self.btn_in, self.lbl_zoom):
            header.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(header)
        layout.addWidget(self.stack, 1)
        self._update_header()

    # --- dữ liệu ---
    def set_folder(self, folder: Path):
        self.folder = folder
        self.index = 0
        self.grid.clear()
        self.reload()

    def reload(self):
        keep = self.current_path()
        selected = {str(p) for p in self.selected_grid_paths()}
        self.paths = ops.list_images(self.folder) if self.folder and self.folder.is_dir() else []
        self.grid.clear()
        for path in self.paths:
            item = QListWidgetItem(path.name)
            item.setData(PATH_ROLE, str(path))
            item.setToolTip(path.name)
            self.grid.addItem(item)
            item.setSelected(str(path) in selected)
        if keep in self.paths:
            self.index = self.paths.index(keep)
        else:
            self.index = max(0, min(self.index, len(self.paths) - 1)) if self.paths else -1
        name = self.folder.name if self.folder else ""
        self.dock.setWindowTitle(f"{name} · {len(self.paths)} ảnh")
        if self.is_single():
            if self.paths:
                self.show_current()
            else:
                self.show_grid()
        self._update_header()

    def is_single(self) -> bool:
        return self.stack.currentWidget() is self.single

    def current_path(self) -> Path | None:
        return self.paths[self.index] if 0 <= self.index < len(self.paths) else None

    def selected_grid_paths(self) -> list[Path]:
        return [Path(i.data(PATH_ROLE)) for i in sorted(self.grid.selectedItems(), key=self.grid.row)]

    def selected_paths(self) -> list[Path]:
        if self.is_single():
            current = self.current_path()
            return [current] if current else []
        return self.selected_grid_paths()

    # --- chế độ xem ---
    def show_current(self):
        path = self.current_path()
        if path:
            self.single.set_image(path)
        self._update_header()

    def show_single(self, index: int | None = None):
        if not self.paths:
            return
        if index is not None:
            self.index = index
        self.stack.setCurrentWidget(self.single)
        self.show_current()
        self.single.setFocus()

    def show_grid(self):
        self.stack.setCurrentWidget(self.grid)
        if self.current_path():
            self.grid.setCurrentRow(self.index)
        self.grid.setFocus()
        self._update_header()

    def toggle_mode(self):
        if self.is_single():
            self.show_grid()
        else:
            row = self.grid.currentRow()
            self.show_single(row if row >= 0 else None)

    def step(self, delta: int):
        if self.paths:
            self.index = (self.index + delta) % len(self.paths)
            self.show_current()

    def _update_header(self):
        single = self.is_single()
        self.btn_mode.setText("Lưới" if single else "Ảnh đơn")
        for widget in (self.btn_out, self.btn_fit, self.btn_in, self.lbl_zoom):
            widget.setVisible(single)
        current = self.current_path()
        if single and current:
            self.lbl_info.setText(f"{self.index + 1}/{len(self.paths)} · {current.name}")
        else:
            self.lbl_info.setText(f"{len(self.paths)} ảnh")

    # --- kéo thả và menu ---
    def start_drag(self, paths: list[Path]):
        if not paths:
            return
        drag = QDrag(self)
        drag.setMimeData(make_mime(MIME_FILES, paths))
        drag.exec_(Qt.CopyAction | Qt.MoveAction, Qt.MoveAction)

    def drag_event(self, event, drop: bool = False):
        paths = read_mime(event.mimeData(), MIME_FILES)
        if not paths or self.folder is None or all(ops.same_path(p.parent, self.folder) for p in paths):
            event.ignore()  # để DockHost nhận folder kéo từ cây
            return
        mode = drop_mode(event)
        accept_drop(event, mode)
        if drop:
            self.set_highlight(False)
            folder = self.folder
            QTimer.singleShot(0, lambda: self.win.request_transfer(paths, folder, mode))
        else:
            self.set_highlight(True)
            self.win.show_drag_hint(paths, self.folder, mode)

    def set_highlight(self, on: bool):
        if on != self._highlight:
            self._highlight = on
            self.setStyleSheet("#pane{border:2px solid #2f80ed;}" if on else "")

    def show_menu(self, global_pos):
        paths = self.selected_paths()
        if not paths:
            return
        self.win.set_active(self.dock)
        menu = QMenu(self)
        menu.addAction("Copy tới…", lambda: self.win.ask_transfer(paths, "copy"))
        menu.addAction("Move tới…", lambda: self.win.ask_transfer(paths, "move"))
        menu.addAction("Tách ra folder mới…", lambda: self.win.split(self))
        menu.addSeparator()
        menu.addAction("Đưa vào Thùng rác", lambda: self.win.delete_paths(paths))
        menu.exec_(global_pos)


class ImageDock(QDockWidget):
    closed = pyqtSignal(object)

    def __init__(self, win: "MainWindow"):
        super().__init__(win.host)
        self.setObjectName(f"dock_{id(self)}")
        self.setFeatures(
            QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
        )
        self.pane = FolderPane(win, self)
        self.setWidget(self.pane)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.closed.emit(self)


class DockHost(QMainWindow):
    """QMainWindow con chứa các docker ảnh; nhận folder kéo từ cây để mở."""

    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        self.setWindowFlags(Qt.Widget)
        self.setDockNestingEnabled(True)
        self.placeholder = QLabel("Kéo folder vào đây\nhoặc double-click trong cây")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.setCentralWidget(self.placeholder)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME_FOLDERS):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        folders = read_mime(event.mimeData(), MIME_FOLDERS)
        if not folders:
            event.ignore()
            return
        event.acceptProposedAction()
        QTimer.singleShot(0, lambda: [self.win.open_folder(f) for f in folders[:MAX_DOCKS]])


# ------------------------------ Dialog ------------------------------
class NameDialog(QDialog):
    """Hỏi tên folder mới; để trống thì dùng tên gợi ý; tạo luôn folder khi bấm OK."""

    def __init__(self, parent, base: Path, default: str, title: str):
        super().__init__(parent)
        self.base, self.default = base, default
        self.folder: Path | None = None
        self.setWindowTitle(title)
        self.edit = QLineEdit(default)
        self.edit.selectAll()
        self.error = QLabel()
        self.error.setStyleSheet("color:#c62828")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Tên folder (để trống = {default}):"))
        layout.addWidget(self.edit)
        layout.addWidget(self.error)
        layout.addWidget(buttons)

    def accept(self):
        name = self.edit.text().strip() or self.default
        try:
            self.folder = ops.create_folder(self.base, name)
        except (ValueError, OSError) as e:
            self.error.setText(str(e))
            return
        super().accept()


class TransferDialog(QDialog):
    def __init__(self, win: "MainWindow", paths: list[Path], source: Path, mode: str):
        super().__init__(win)
        self.win, self.source, self.mode = win, source, mode
        self.dest: Path | None = None
        self._browsed: Path | None = None
        count = sum(ops.is_image(p) for p in paths) or len(paths)
        self.setWindowTitle(f"Chuyển {count} ảnh từ {source.name} tới…")
        self.counts = {f: ops.count_images(f) for f in ops.list_subfolders(win.base)}

        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Lọc theo tên")
        self.filter.textChanged.connect(self._fill)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self._finish(self.mode))
        self.error = QLabel()
        self.error.setStyleSheet("color:#c62828")
        new_button = QPushButton("Folder mới…")
        new_button.clicked.connect(self._new_folder)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        copy_button = QPushButton("Copy")
        copy_button.clicked.connect(lambda: self._finish("copy"))
        move_button = QPushButton("Move")
        move_button.clicked.connect(lambda: self._finish("move"))
        (copy_button if mode == "copy" else move_button).setDefault(True)

        row = QHBoxLayout()
        row.addWidget(new_button)
        row.addWidget(browse)
        row.addStretch(1)
        row.addWidget(copy_button)
        row.addWidget(move_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.filter)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.error)
        layout.addLayout(row)
        self.resize(420, 480)
        self._fill()

    def _fill(self):
        text = self.filter.text().lower()
        self.list.clear()
        for folder, count in self.counts.items():
            if text not in folder.name.lower():
                continue
            is_source = ops.same_path(folder, self.source)
            item = QListWidgetItem(f"{folder.name}  ({count})" + ("  — nguồn" if is_source else ""))
            item.setData(PATH_ROLE, str(folder))
            if is_source:
                item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)

    def _new_folder(self):
        dialog = NameDialog(self, self.win.base, ops.next_folder_name(self.win.base, self.source.name), "Folder mới")
        if dialog.exec_() != QDialog.Accepted:
            return
        self.counts[dialog.folder] = 0
        self.counts = dict(sorted(self.counts.items(), key=lambda kv: ops.natural_key(kv[0].name)))
        self.filter.clear()
        self._fill()
        for i in range(self.list.count()):
            if ops.same_path(Path(self.list.item(i).data(PATH_ROLE)), dialog.folder):
                self.list.setCurrentRow(i)

    def _browse(self):
        chosen = QFileDialog.getExistingDirectory(self, "Chọn folder đích", str(self.win.base))
        if chosen:
            self._browsed = Path(chosen)
            self.list.clearSelection()
            self.error.setText(f"Đích: {chosen}")

    def _finish(self, mode: str):
        item = self.list.currentItem()
        dest = Path(item.data(PATH_ROLE)) if item is not None and item.isSelected() else self._browsed
        if dest is None:
            self.error.setText("Chọn folder đích trước.")
            return
        if ops.same_path(dest, self.source):
            self.error.setText("Nguồn và đích là một folder.")
            return
        self.dest, self.mode = dest, mode
        self.accept()


# ------------------------------ Cửa sổ chính ------------------------------
class MainWindow(QMainWindow):
    def __init__(self, settings_file: Path | None = None):
        super().__init__()
        self.setWindowTitle("Manager Folder v3")
        self.resize(1400, 900)
        self.settings_file = settings_file or ops.settings_path()
        self.settings = ops.load_settings(self.settings_file)
        self.base: Path | None = None
        self.loader = ThumbLoader(self)
        self.docks: list[ImageDock] = []
        self.active: ImageDock | None = None
        self.undo_stack: list[ops.Report] = []

        self.tree = FolderTree(self)
        self.host = DockHost(self)
        self.btn_thumb = QPushButton("Thumb")
        self.btn_names = QPushButton("Tên")
        for button in (self.btn_thumb, self.btn_names):
            button.setCheckable(True)
        self.btn_thumb.setChecked(True)
        self.btn_thumb.clicked.connect(lambda: self._set_tree_mode(True))
        self.btn_names.clicked.connect(lambda: self._set_tree_mode(False))
        modes = QHBoxLayout()
        modes.addWidget(self.btn_thumb)
        modes.addWidget(self.btn_names)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addLayout(modes)
        left_layout.addWidget(self.tree, 1)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(self.host)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 1100])
        self.setCentralWidget(splitter)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_dock = QDockWidget("Log", self)
        self.log_dock.setObjectName("log")
        self.log_dock.setWidget(self.log_view)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.log_dock)

        toolbar = self.addToolBar("Chính")
        toolbar.setObjectName("main_toolbar")
        toolbar.setMovable(False)
        toolbar.addAction("Chọn folder chính…", self.pick_base)
        self.lbl_base = QLabel("  (chưa chọn folder chính)  ")
        toolbar.addWidget(self.lbl_base)
        self._action(toolbar, "Làm mới", "F5", self.refresh_all)
        self._action(toolbar, "Undo", "Ctrl+Z", self.undo_last)
        self._action(None, "Tách ra folder mới", "Ctrl+N", self._split_active)
        self._action(None, "Đưa vào Thùng rác", "Delete", self.delete_selected)

        QApplication.instance().focusChanged.connect(self._focus_changed)
        geometry = self.settings.get("geometry")
        if isinstance(geometry, str):
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
        last = self.settings.get("last_base")
        if isinstance(last, str) and Path(last).is_dir():
            self.set_base(Path(last))

    def _action(self, toolbar, text: str, shortcut: str, slot) -> QAction:
        action = QAction(text, self)
        action.setShortcut(shortcut)
        action.triggered.connect(slot)
        self.addAction(action)
        if toolbar is not None:
            toolbar.addAction(action)
        return action

    # --- log, trạng thái, settings ---
    def log(self, text: str):
        self.log_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {text}")

    def say(self, text: str):
        self.statusBar().showMessage(text, 8000)
        self.log(text)

    def show_drag_hint(self, paths: list[Path], dest: Path, mode: str):
        count = sum(ops.is_image(p) for p in paths) or len(paths)
        verb = "Copy" if mode == "copy" else "Move"
        extra = "" if mode == "copy" else " · Ctrl = Copy"
        self.statusBar().showMessage(f"{verb} {count} ảnh → {dest.name}{extra}")

    def _save_settings(self):
        try:
            ops.save_settings(self.settings, self.settings_file)
        except OSError as e:
            self.log(f"Không lưu được settings: {e}")

    def closeEvent(self, event):
        self.settings["geometry"] = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self._save_settings()
        super().closeEvent(event)

    # --- folder chính, cây, docker ---
    def pick_base(self):
        last = self.settings.get("last_base")
        start = Path(last) if isinstance(last, str) and Path(last).is_dir() else APP_DIR
        chosen = QFileDialog.getExistingDirectory(self, "Chọn folder chính", str(start))
        if chosen:
            self.set_base(Path(chosen))

    def set_base(self, folder: Path):
        self.base = folder
        self.lbl_base.setText(f"  {folder}  ")
        for dock in list(self.docks):
            dock.close()
        self.tree.populate()
        self.settings["last_base"] = str(folder)
        self._save_settings()

    def _set_tree_mode(self, thumbs: bool):
        self.btn_thumb.setChecked(thumbs)
        self.btn_names.setChecked(not thumbs)
        self.tree.set_thumb_mode(thumbs)

    def _focus_changed(self, _old, new):
        while new is not None:
            if isinstance(new, ImageDock):
                self.set_active(new)
                return
            new = new.parentWidget()

    def set_active(self, dock: ImageDock):
        self.active = dock

    def open_folder(self, folder: Path) -> ImageDock:
        for dock in self.docks:
            if dock.pane.folder is not None and ops.same_path(dock.pane.folder, folder):
                dock.show()
                dock.raise_()
                self.set_active(dock)
                return dock
        if len(self.docks) >= MAX_DOCKS:
            dock = self.active if self.active in self.docks else self.docks[-1]
            dock.pane.set_folder(folder)
            dock.raise_()
            return dock
        dock = ImageDock(self)
        dock.closed.connect(self._dock_closed)
        anchor = {1: (0, Qt.Horizontal), 2: (0, Qt.Vertical), 3: (1, Qt.Vertical)}.get(len(self.docks))
        if anchor and not self.docks[anchor[0]].isFloating():
            self.host.splitDockWidget(self.docks[anchor[0]], dock, anchor[1])
        else:
            self.host.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.docks.append(dock)
        self.host.placeholder.hide()
        dock.pane.set_folder(folder)
        self.set_active(dock)
        return dock

    def _dock_closed(self, dock: ImageDock):
        if dock in self.docks:
            self.docks.remove(dock)
        if self.active is dock:
            self.active = self.docks[-1] if self.docks else None
        self.host.placeholder.setVisible(not self.docks)
        dock.deleteLater()

    def refresh_all(self):
        if self.base is None:
            return
        if not self.base.is_dir():
            self.say(f"Folder chính không còn: {self.base}")
            self.base = None
            self.tree.clear()
            for dock in list(self.docks):
                dock.close()
            return
        self.tree.refresh()
        for dock in list(self.docks):
            folder = dock.pane.folder
            if folder is None or not folder.is_dir():
                self.log(f"Folder không còn, đóng docker: {folder}")
                dock.close()
            else:
                dock.pane.reload()

    # --- thao tác file ---
    def request_transfer(self, paths, dest: Path, mode: str, confirm: bool = True):
        paths = [Path(p) for p in paths]
        if not paths:
            return
        if all(ops.same_path(p.parent, dest) for p in paths):
            self.say("Nguồn và đích là một folder.")
            return
        count = sum(ops.is_image(p) for p in paths) or len(paths)
        verb = "Copy" if mode == "copy" else "Move"
        if confirm and count >= CONFIRM_AT:
            sources = ", ".join(sorted({p.parent.name for p in paths}, key=ops.natural_key))
            answer = QMessageBox.question(self, "Xác nhận", f"{verb} {count} ảnh từ {sources} → {dest.name}?")
            if answer != QMessageBox.Yes:
                return
        self.finish_report(ops.transfer(paths, dest, mode))

    def finish_report(self, report: ops.Report, title: str | None = None):
        if report.done:
            self.undo_stack.append(report)
        if title is None:
            images = sum(ops.is_image(target) for _, target in report.done)
            names = {s.parent.name for s, _ in report.done} | {p.parent.name for p in report.identical}
            sources = ", ".join(sorted(names, key=ops.natural_key))
            verb = "Copy" if report.mode == "copy" else "Move"
            title = f"{verb} {images} ảnh {sources} → {report.dest.name}"
        extra = []
        if report.renamed:
            extra.append(f"{len(report.renamed)} đổi tên")
        if report.identical:
            extra.append(f"{len(report.identical)} trùng hệt")
        if report.errors:
            extra.append(f"{len(report.errors)} lỗi")
        self.say(title + (f" ({', '.join(extra)})" if extra else ""))
        for error in report.errors:
            self.log(error)
        if extra:
            QMessageBox.information(self, "Kết quả", report_details(report))
        self.refresh_all()

    def ask_transfer(self, paths: list[Path], mode: str):
        if not paths or self.base is None:
            return
        dialog = TransferDialog(self, paths, paths[0].parent, mode)
        if dialog.exec_() == QDialog.Accepted:
            self.request_transfer(paths, dialog.dest, dialog.mode)

    def _split_active(self):
        if self.active is not None:
            self.split(self.active.pane)

    def split(self, pane: FolderPane):
        paths = pane.selected_paths()
        if not paths or self.base is None or pane.folder is None:
            self.say("Chọn ảnh cần tách trước.")
            return
        dialog = NameDialog(self, self.base, ops.next_folder_name(self.base, pane.folder.name), "Tách ra folder mới")
        if dialog.exec_() == QDialog.Accepted:
            self.log(f"Tạo folder: {dialog.folder.name}")
            self.request_transfer(paths, dialog.folder, "move", confirm=False)

    def new_folder(self):
        if self.base is None:
            return
        folders = self.tree.selected_folders() or ops.list_subfolders(self.base)
        sample = folders[-1].name if folders else "001"
        dialog = NameDialog(self, self.base, ops.next_folder_name(self.base, sample), "Folder mới")
        if dialog.exec_() == QDialog.Accepted:
            self.say(f"Tạo folder: {dialog.folder.name}")
            self.refresh_all()

    def merge(self, folders: list[Path]):
        if len(folders) < 2:
            return
        target = ops.merge_target(folders)
        if target is None:
            names = [f.name for f in folders]
            name, ok = QInputDialog.getItem(self, "Merge", "Không folder nào có số. Chọn folder đích:", names, 0, False)
            if not ok:
                return
            target = folders[names.index(name)]
        sources = [f for f in folders if not ops.same_path(f, target)]
        lines = "\n".join(f"  • {f.name} ({ops.count_files(f)} file)" for f in sources)
        text = f"Gộp vào {target.name}:\n{lines}\n\nFolder nào rỗng sau khi chuyển sẽ bị xóa."
        if QMessageBox.question(self, "Merge", text) != QMessageBox.Yes:
            return
        result = ops.merge_folders(target, sources)
        for folder, rest in result.leftovers.items():
            shown = "\n".join(rest[:20]) + (f"\n… và {len(rest) - 20} mục nữa" if len(rest) > 20 else "")
            box = QMessageBox(QMessageBox.Question, "Còn sót file", f"{folder.name} vẫn còn:\n{shown}", parent=self)
            box.addButton("Giữ lại", QMessageBox.RejectRole)
            to_trash = box.addButton("Đưa vào Thùng rác", QMessageBox.AcceptRole)
            box.exec_()
            if box.clickedButton() is to_trash:
                try:
                    ops.trash(folder)
                    self.log(f"Đã đưa {folder.name} vào Thùng rác.")
                except OSError as e:
                    self.log(str(e))
        self.finish_report(result.report, f"Merge {len(sources)} folder → {target.name}")

    def delete_paths(self, paths: list[Path]):
        if not paths:
            return
        count, errors = ops.trash_files(paths)
        self.say(f"Đã đưa {count} file vào Thùng rác.")
        for error in errors:
            self.log(error)
        if errors:
            QMessageBox.warning(self, "Lỗi", "\n".join(errors[:40]))
        self.refresh_all()

    def delete_selected(self):
        focus = QApplication.focusWidget()
        if focus is not None and (focus is self.tree or self.tree.isAncestorOf(focus)):
            paths = self.tree.selected_images()
        else:
            paths = self.active.pane.selected_paths() if self.active else []
        self.delete_paths(paths)

    def trash_folders(self, folders: list[Path]):
        names = ", ".join(f.name for f in folders)
        if QMessageBox.question(self, "Thùng rác", f"Đưa {len(folders)} folder vào Thùng rác?\n{names}") != QMessageBox.Yes:
            return
        for folder in folders:
            try:
                ops.trash(folder)
                self.log(f"Đã đưa {folder.name} vào Thùng rác.")
            except OSError as e:
                self.log(str(e))
        self.refresh_all()

    def undo_last(self):
        if not self.undo_stack:
            self.say("Không có thao tác để hoàn tác.")
            return
        report = self.undo_stack.pop()
        notes = ops.undo(report)
        if report.mode == "move" and report.identical:
            notes.append(f"{len(report.identical)} file trùng hệt đã ở Thùng rác, không khôi phục.")
        verb = "Copy" if report.mode == "copy" else "Move"
        self.say(f"Đã hoàn tác: {verb} {len(report.done)} file → {report.dest.name}")
        if notes:
            QMessageBox.information(self, "Hoàn tác", "\n".join(notes))
        self.refresh_all()


def main():
    app = QApplication(sys.argv)
    qss = APP_DIR / "MacOS.qss"
    if qss.is_file():
        app.setStyleSheet(qss.read_text(encoding="utf-8"))
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Chạy để thấy test qua**

Run: `python -m unittest test_folder_ops -v`
Expected: 41 test, tất cả `ok`. Nếu `test_fifth_folder_replaces_active_dock` hỏng ở `assertIs(self.win.active, self.win.docks[0])`, kiểm tra nhánh "đã mở sẵn" trong `open_folder` có gọi `set_active` không.

- [ ] **Step 6: Commit**

```bash
git add manager_image/030_managerFolder/manager_folder3.py manager_image/030_managerFolder/MacOS.qss manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add Manager Folder v3 UI: folder tree, image docks, drag and drop, split, merge, undo"
```

---

### Task 8: README, requirements và kiểm tra tay

**Files:**
- Create: `manager_image/030_managerFolder/README.md`
- Create: `manager_image/030_managerFolder/requirements.txt`

**Interfaces:**
- Consumes: `manager_folder3.py`, `test_folder_ops.py` (Task 7)

- [ ] **Step 1: Viết `requirements.txt`**

```text
PyQt5>=5.15
```

- [ ] **Step 2: Viết `README.md`**

````markdown
# 030_managerFolder — Manager Folder v3

App PyQt5 để sắp xếp ảnh theo folder. App có cây folder kèm số ảnh, tối đa 4 docker xem ảnh, kéo thả move/copy, tách và gộp folder, và Thùng rác. Thư mục này chạy độc lập: copy cả thư mục sang máy khác là chạy được.

## Các file

| File | Chức năng |
|---|---|
| `manager_folder3.py` | Giao diện. Chạy file này. |
| `folder_ops.py` | Logic không dùng giao diện: sắp xếp, đặt tên folder, chuyển file, undo, settings. |
| `test_folder_ops.py` | Test cho `folder_ops.py` và smoke test giao diện. |
| `MacOS.qss` | Stylesheet. |

## Cài và chạy

```powershell
pip install -r requirements.txt
python manager_folder3.py
```

Folder chính lần trước được lưu ở `%APPDATA%\ManagerFolder3\settings.json`. Lần đầu mở, dialog chọn folder mở ở thư mục chứa chương trình.

## Thao tác

- **Mở folder vào docker:** double-click folder trong cây, hoặc kéo folder sang vùng bên phải. Tối đa 4 docker. Khi đã đủ 4 thì folder mới thay folder của docker đang chọn.
- **Lưới và ảnh đơn:** dùng nút ở đầu docker. Trong chế độ ảnh đơn:
  - con lăn để zoom;
  - double-click để chuyển giữa fit và 100%;
  - kéo chuột để pan khi đã zoom;
  - ◀ ▶ hoặc phím ←/→ để xem ảnh trước/sau.
- **Move/Copy:** kéo ảnh sang docker khác hoặc lên folder trong cây. Kéo là Move, giữ Ctrl khi thả là Copy. Cũng có thể chuột phải chọn **Copy tới…** hoặc **Move tới…**.
- **File đi kèm** cùng tên (`001.png` + `001.txt`) luôn đi theo ảnh.
- **Khi đích có sẵn file cùng tên:**
  - Giống hệt nội dung: bỏ qua. Nếu đang Move thì file nguồn vào Thùng rác.
  - Khác nội dung: đổi thành `tên_1`, có thông báo.
- **Tách ra folder mới** (chuột phải hoặc Ctrl+N): tên gợi ý là số lớn nhất cùng tiền tố + 1.
- **Merge:** chọn ≥ 2 folder trong cây rồi chuột phải. Ảnh được dồn về folder có số nhỏ nhất. Folder rỗng thì bị xóa, folder còn sót file thì app hỏi.
- **Delete:** đưa ảnh đang chọn vào Thùng rác.
- **Ctrl+Z:** hoàn tác Move/Copy/Split/Merge gần nhất.

## Phím tắt

| Phím | Tác dụng |
|---|---|
| F5 | Làm mới |
| Ctrl+Z | Undo |
| Delete | Đưa ảnh đang chọn vào Thùng rác |
| ←/→ | Ảnh trước/sau (chế độ ảnh đơn) |
| Ctrl+N | Tách ảnh đang chọn ra folder mới |
| Ctrl khi thả | Copy thay vì Move |

## Chạy test

Test tự bật chế độ `offscreen`, không mở cửa sổ và không đưa file thật vào Thùng rác.

```powershell
cd manager_image\030_managerFolder
python -m unittest test_folder_ops -v
```

## Kiểm tra tay

Làm trên **bản copy** của một folder ảnh, đừng làm trên dữ liệu thật.

1. Chọn folder chính. Cây phải xếp `Group_1, Group_2, …, Group_10`, cột #Ảnh đúng số ảnh. Đóng rồi mở lại app: folder chính được nạp lại.
2. Mở rộng một folder: thấy thumbnail. Bấm **Tên** thì chỉ còn tên.
3. Double-click 5 folder: chỉ có 4 docker, xếp 2×2. Folder thứ 5 thay folder của docker vừa click.
4. Kéo cạnh docker cho hẹp và rộng: lưới đổi giữa 1, 2 và 3 cột, thumbnail luôn lấp đầy chiều ngang.
5. Chế độ ảnh đơn:
   - con lăn để zoom, kéo để pan, double-click để chuyển fit/100%;
   - ◀ ▶ và ←/→ chuyển ảnh, đến cuối thì quay về đầu.
6. Kéo 2 ảnh từ docker A sang docker B:
   - thanh trạng thái hiện `Move 2 ảnh → … · Ctrl = Copy`, docker B có viền xanh;
   - thả xong thì số ảnh trên tiêu đề cả hai docker và trong cây đều cập nhật.
7. Giữ Ctrl khi thả: ảnh được copy, nguồn vẫn còn. Ctrl+Z: bản copy vào Thùng rác.
8. Kéo ảnh lên một folder trong cây: ảnh được chuyển vào folder đó.
9. Chuột phải chọn **Move tới…**: folder nguồn bị làm mờ. Thử **Folder mới…** và **Browse…**.
10. Copy một ảnh sang folder đã có ảnh cùng tên khác nội dung: có popup báo đổi tên thành `_1`.
11. Chọn ≥ 20 ảnh rồi kéo: app hỏi xác nhận.
12. Tách ra folder mới: tên gợi ý đúng. Thử để trống, thử nhập tên đã có (báo lỗi ngay trong dialog), thử Cancel.
13. Merge 3 folder: dồn về folder số nhỏ nhất, các folder rỗng biến mất. Tạo folder con trong một folder nguồn trước khi merge: app hỏi Giữ lại hay Thùng rác.
14. Delete một ảnh có `.txt` đi kèm: cả hai vào Thùng rác Windows.
15. Chuột phải lên folder chọn **Đưa vào Thùng rác**: có hỏi xác nhận, folder xuất hiện trong Thùng rác Windows.
````

- [ ] **Step 3: Chạy toàn bộ test**

Run: `cd manager_image/030_managerFolder` rồi `python -m unittest test_folder_ops -v`
Expected: 41 test, tất cả `ok`.

- [ ] **Step 4: Kiểm tra tay**

Copy dữ liệu mẫu ra thư mục tạm, rồi chạy app trên bản copy:

```powershell
Copy-Item -Recurse "D:\001_Personal_Proj\Comfy\ComfyResult\Krea2_2026_11_21\duplicate_groups" "$env:TEMP\mf3_sample"
python manager_folder3.py
```

Chọn `%TEMP%\mf3_sample` làm folder chính và làm 15 bước "Kiểm tra tay" trong README. Ghi lại bước nào hỏng rồi sửa trước khi commit. Bước 3 có thể cho thấy placeholder vẫn chiếm chỗ khi đã có docker. Nếu vậy, thêm `self.host.placeholder.setMaximumSize(0, 0)` cạnh `hide()` trong `open_folder`, và `setMaximumSize(16777215, 16777215)` khi hiện lại trong `_dock_closed`.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/README.md manager_image/030_managerFolder/requirements.txt
git commit -m "Add README, requirements and manual checklist for Manager Folder v3"
```
