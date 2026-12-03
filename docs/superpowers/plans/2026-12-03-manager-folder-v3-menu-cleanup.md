# Manager Folder v3: cây đệ quy, menu bar, đổi tên, dọn dẹp. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cây folder hiện folder con và ảnh ở mọi cấp. Thêm menu bar có phím tắt, mẫu tên theo tag, F2 đổi tên, đánh số lại folder, đổi tên ảnh hàng loạt, xóa folder rỗng và gỡ folder chỉ có 1 ảnh.

**Architecture:**
- Logic thuần nằm trong `folder_ops.py` và được test bằng `unittest`:
  - mẫu tên;
  - đếm đệ quy;
  - đổi tên 2 bước;
  - tìm folder rỗng và folder 1 ảnh;
  - gỡ folder 1 ảnh.
- Giao diện nằm trong `manager_folder3.py`: cây, menu, dialog.
- Đổi tên và gỡ folder đều trả về `Report(mode="move")`, nên `undo()` hiện có hoàn tác được mà không phải sửa.

**Tech Stack:** Python 3.13, PyQt5 5.15, `unittest` với `QT_QPA_PLATFORM=offscreen`.

**Spec:** `docs/superpowers/specs/2026-12-03-manager-folder-v3-menu-cleanup-design.md`

## Global Constraints

- Mọi file nằm trong `manager_image/030_managerFolder/`. Không import từ thư mục khác của repo.
- Không xóa vĩnh viễn:
  - file và folder chỉ đi vào Thùng rác qua `ops.trash`;
  - `rmdir` chỉ dùng cho folder đã rỗng.
- Natural sort (`ops.natural_key`) ở mọi danh sách.
- File đi kèm (cùng stem, cùng folder) luôn đi theo ảnh.
- Quy tắc trùng tên khi chuyển file giữ như cũ:
  - giống hệt: bỏ qua, và nếu là move thì nguồn vào Thùng rác;
  - khác nội dung: đổi thành `stem_k`, có báo.
- Settings ở `%APPDATA%\ManagerFolder3\settings.json`. Hai khóa mới: `folder_template` và `image_template`.
- Chữ trên giao diện là tiếng Việt.
- Lệnh chạy test (luôn chạy từ thư mục app):
  ```
  cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v
  ```
- Test không được mở dialog modal (`exec_`, `QMessageBox`), vì ở chế độ offscreen sẽ treo hoặc crash. Test gọi thẳng hàm logic, hoặc gọi phương thức `MainWindow` nhận tham số sẵn.
- Commit message kết thúc bằng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

---

### Task 1: Mẫu tên theo tag (`folder_ops.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`: thêm import `date`; tách `validate_name` ra khỏi `create_folder`; thêm các hàm mẫu tên sau `merge_target`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm class `TemplateTest`.

**Interfaces:**
- Consumes: `format_folder_name`, `parse_folder_name`, `list_subfolders` (đã có).
- Produces:
  - `TAGS: tuple[str, ...]`
  - `validate_template(tokens, allow_stem: bool = True) -> str | None`
  - `template_prefix(tokens, parent: Path, stem: str = "", today: date | None = None) -> str`
  - `render_name(tokens, number: int, parent: Path, stem: str = "", today: date | None = None) -> str`
  - `next_template_name(parent: Path, tokens, today: date | None = None) -> str`
  - `validate_name(name: str) -> str`: trả tên đã strip, hoặc raise `ValueError`.
  - Token là dict:
    - `{"tag": "text", "value": str}`
    - `{"tag": "parent"}`
    - `{"tag": "date"}`
    - `{"tag": "stem"}`
    - `{"tag": "num", "width": 1..4}`

- [ ] **Step 1: Viết test lỗi**

Thêm vào `test_folder_ops.py`, ngay sau class `NamingTest`:

```python
from datetime import date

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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.TemplateTest -v`
Expected: FAIL / ERROR `AttributeError: module 'folder_ops' has no attribute 'validate_template'`

- [ ] **Step 3: Viết code**

Trong `folder_ops.py`:
- thêm `from datetime import date` sau `from dataclasses import dataclass, field`;
- thay khối `_BAD_CHARS` / `create_folder` bằng đoạn dưới;
- chèn các hàm mẫu tên ngay sau `merge_target`.

```python
_BAD_CHARS = set('<>:"/\\|?*')


def validate_name(name: str) -> str:
    """Tên file/folder hợp lệ trên Windows; trả tên đã strip, sai thì ValueError."""
    name = name.strip()
    if (
        not name
        or name in (".", "..")
        or name.endswith((".", " "))
        or any(c in _BAD_CHARS or ord(c) < 32 for c in name)
    ):
        raise ValueError(f"Tên không hợp lệ: {name!r}")
    return name


def create_folder(base: Path, name: str) -> Path:
    name = validate_name(name)
    folder = Path(base) / name
    if os.path.lexists(folder):
        raise ValueError(f"{name} đã tồn tại.")
    folder.mkdir()
    return folder
```

```python
TAGS = ("text", "parent", "date", "stem", "num")


def validate_template(tokens, allow_stem: bool = True) -> str | None:
    """Lý do mẫu tên sai, hoặc None nếu dùng được. Tag Số bắt buộc, đúng một, nằm cuối."""
    if not isinstance(tokens, list) or not tokens:
        return "Mẫu tên đang rỗng."
    if not all(isinstance(t, dict) for t in tokens):
        return "Mẫu tên hỏng."
    tags = [t.get("tag") for t in tokens]
    if tags.count("num") != 1:
        return "Mẫu phải có đúng một tag Số."
    if tags[-1] != "num":
        return "Tag Số phải nằm cuối."
    for token in tokens:
        tag = token.get("tag")
        if tag not in TAGS or (tag == "stem" and not allow_stem):
            return f"Tag không dùng được: {tag!r}"
        if tag == "text" and not str(token.get("value", "")).strip():
            return "Tag Chữ đang rỗng."
        if tag == "num" and token.get("width") not in (1, 2, 3, 4):
            return "Độ rộng số phải từ 1 đến 4."
    return None


def template_prefix(tokens, parent: Path, stem: str = "", today: date | None = None) -> str:
    today = today or date.today()
    values = {"parent": Path(parent).name, "date": today.strftime("%Y%m%d"), "stem": stem}
    return "_".join(
        str(t.get("value", "")).strip() if t["tag"] == "text" else values[t["tag"]]
        for t in tokens
        if t["tag"] != "num"
    )


def render_name(tokens, number: int, parent: Path, stem: str = "", today: date | None = None) -> str:
    return format_folder_name(template_prefix(tokens, parent, stem, today), number, tokens[-1]["width"])


def next_template_name(parent: Path, tokens, today: date | None = None) -> str:
    """Số lớn nhất + 1 trong các folder con của `parent` có cùng tiền tố với mẫu."""
    prefix = template_prefix(tokens, parent, today=today)
    numbers = [
        p[1]
        for folder in list_subfolders(parent)
        if (p := parse_folder_name(folder.name)) and p[0] == prefix
    ]
    return format_folder_name(prefix, max(numbers, default=0) + 1, tokens[-1]["width"])
```

- [ ] **Step 4: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS, gồm `NamingTest.test_create_folder` cũ (thông báo lỗi đổi chữ nhưng vẫn là `ValueError`).

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add tag-based name templates to folder_ops

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Đếm ảnh đệ quy và liệt kê mọi folder (`folder_ops.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`: thêm hàm sau `count_files`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm vào `ListingTest`.

**Interfaces:**
- Produces:
  - `count_images_deep(folder: Path) -> int`: số ảnh trong mọi folder con cháu, **không** tính ảnh nằm trực tiếp trong `folder`.
  - `all_folders(base: Path) -> list[Path]`: mọi folder con cháu, theo thứ tự cây (cha trước con, natural sort từng cấp), không gồm `base`.

- [ ] **Step 1: Viết test lỗi**

Thêm vào class `ListingTest`:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.ListingTest -v`
Expected: ERROR `AttributeError: ... 'count_images_deep'`

- [ ] **Step 3: Viết code**

Thêm vào `folder_ops.py`, ngay sau `count_files`:

```python
def count_images_deep(folder: Path) -> int:
    """Số ảnh trong các folder con cháu (không tính ảnh nằm thẳng trong `folder`)."""
    walker = os.walk(folder)  # os.walk bỏ qua lỗi truy cập
    next(walker, None)
    return sum(is_image(Path(name)) for _root, _dirs, files in walker for name in files)


def all_folders(base: Path) -> list[Path]:
    """Mọi folder con cháu của `base` theo thứ tự cây: cha trước con, natural sort từng cấp."""
    found: list[Path] = []

    def walk(folder: Path):
        try:
            subfolders = list_subfolders(folder)
        except OSError:
            return
        for sub in subfolders:
            found.append(sub)
            walk(sub)

    walk(Path(base))
    return found
```

- [ ] **Step 4: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add recursive image count and folder listing

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Đổi tên 2 bước có undo (`folder_ops.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`:
  - thêm field `label` vào `Report`;
  - `_qfile_op` hỗ trợ đổi tên folder;
  - thêm các hàm đổi tên sau `trash_files`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm class `RenameTest`.

**Interfaces:**
- Consumes: `render_name`, `validate_name` (Task 1); `file_group`, `natural_key`, `same_path`, `undo` (đã có).
- Produces:
  - `Report.label: str = ""` (field cuối cùng).
  - `rename_paths(pairs: list[tuple[Path, Path]], label: str = "") -> Report`
    - `mode="move"`;
    - `done` ghi từng bước thật, kể cả bước qua tên tạm;
    - `renamed` để trống, để không bật popup.
  - `single_rename_pairs(path: Path, new_name: str) -> list[tuple[Path, Path]]`
    - folder: đổi tên folder;
    - ảnh: `new_name` là stem mới, áp lên cả nhóm file đi kèm;
    - tên sai thì `ValueError`.
  - `image_rename_pairs(images, tokens, today=None) -> list[tuple[Path, Path]]`
  - `folder_rename_pairs(folders, tokens, today=None) -> list[tuple[Path, Path]]`
  - `rename_conflicts(pairs) -> list[Path]`: các `new` bị trùng (trong danh sách, hoặc với file/folder ngoài danh sách) hoặc có tên không hợp lệ.

- [ ] **Step 1: Viết test lỗi**

Thêm vào `test_folder_ops.py`, ngay sau class `UndoTest`:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.RenameTest -v`
Expected: ERROR `AttributeError: ... 'rename_conflicts'`

- [ ] **Step 3: Viết code**

Trong `folder_ops.py`, thêm field cuối vào `Report`:

```python
    errors: list[str] = field(default_factory=list)
    label: str = ""
```

Thay `_qfile_op`. `QFile.rename` không chắc đổi được tên folder, nên folder dùng `os.rename`. File vẫn dùng QFile để còn chuyển được qua ổ khác.

```python
def _qfile_op(source: Path, target: Path, mode: str) -> tuple[bool, str]:
    if mode == "move" and Path(source).is_dir():
        try:
            os.rename(source, target)
        except OSError as e:
            return False, str(e)
        return True, ""
    file = QFile(str(source))
    ok = file.rename(str(target)) if mode == "move" else file.copy(str(target))
    return ok, file.errorString()
```

Thêm ngay sau `trash_files`:

```python
def _key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def rename_paths(pairs, label: str = "") -> Report:
    """Đổi tên 2 bước (qua tên tạm) để đổi chéo không đè nhau; report.done ghi từng bước nên undo() đi ngược được."""
    pairs = [(Path(old), Path(new)) for old, new in pairs if str(old) != str(new)]
    report = Report("move", pairs[0][1].parent if pairs else Path("."), label=label)
    staged: list[tuple[Path, Path]] = []
    for i, (old, _new) in enumerate(pairs):
        tmp = old.with_name(f".__mf3_tmp_{i}_{old.name}")
        ok, error = _qfile_op(old, tmp, "move")
        if not ok:
            report.errors.append(f"{old.name}: {error}")
            for done_old, done_tmp in reversed(staged):
                _qfile_op(done_tmp, done_old, "move")
            report.done.clear()
            return report
        staged.append((old, tmp))
        report.done.append((old, tmp))
    for (old, new), (_old, tmp) in zip(pairs, staged):
        ok, error = _qfile_op(tmp, new, "move")
        if ok:
            report.done.append((tmp, new))
        else:
            report.errors.append(f"{old.name} → {new.name}: {error} (đang giữ tên tạm {tmp.name})")
    return report


def single_rename_pairs(path: Path, new_name: str) -> list[tuple[Path, Path]]:
    """Folder: đổi tên folder. Ảnh: new_name là stem mới cho cả nhóm file đi kèm."""
    path = Path(path)
    new_name = validate_name(new_name)
    if path.is_dir():
        return [(path, path.with_name(new_name))]
    return [(f, f.with_name(new_name + f.suffix)) for f in file_group(path)]


def image_rename_pairs(images, tokens, today: date | None = None) -> list[tuple[Path, Path]]:
    """Đánh số 1, 2, 3… theo natural sort tên cũ; mỗi ảnh kéo theo file đi kèm."""
    seen, firsts = set(), []
    for image in sorted(map(Path, images), key=lambda p: natural_key(p.name)):
        key = (_key(image.parent), image.stem)
        if key not in seen:
            seen.add(key)
            firsts.append(image)
    pairs = []
    for number, image in enumerate(firsts, 1):
        stem = render_name(tokens, number, image.parent, image.stem, today)
        pairs += [(f, f.with_name(stem + f.suffix)) for f in file_group(image)]
    return pairs


def folder_rename_pairs(folders, tokens, today: date | None = None) -> list[tuple[Path, Path]]:
    folders = sorted(map(Path, folders), key=lambda p: natural_key(p.name))
    return [(f, f.with_name(render_name(tokens, n, f.parent, today=today))) for n, f in enumerate(folders, 1)]


def rename_conflicts(pairs) -> list[Path]:
    """Các tên mới bị trùng nhau, trùng file/folder không nằm trong danh sách, hoặc không hợp lệ."""
    olds = {_key(old) for old, _ in pairs}
    seen, bad = set(), []
    for _old, new in pairs:
        key = _key(new)
        try:
            valid = validate_name(new.name) == new.name
        except ValueError:
            valid = False
        if not valid or key in seen or (key not in olds and os.path.lexists(new)):
            bad.append(new)
        seen.add(key)
    return bad
```

- [ ] **Step 4: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS. Riêng `UndoTest` và `MergeTest` phải vẫn pass sau khi `_qfile_op` thay đổi.

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add two-step rename with undo and rename pair builders

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Tìm folder rỗng, folder 1 ảnh, gỡ folder 1 ảnh (`folder_ops.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/folder_ops.py`: thêm các hàm dọn dẹp sau `merge_folders`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm class `CleanupTest`.

**Interfaces:**
- Consumes: `all_folders` (Task 2); `transfer`, `trash`, `is_image`, `same_path`, `natural_key`, `undo` (đã có).
- Produces:
  - `JUNK_FILES: set[str]`, `is_junk(name: str) -> bool`
  - `find_empty_folders(base: Path) -> list[Path]`: chỉ folder rỗng ở cấp cao nhất, không gồm `base`, natural sort theo đường dẫn tương đối.
  - `find_single_image_folders(base: Path) -> list[tuple[Path, Path]]`: các cặp `(folder, ảnh)`, theo thứ tự cây.
  - `flatten_folders(items, base: Path) -> Report`
    - `mode="move"`, `dest=base`;
    - `label = f"Gỡ {len(items)} folder 1 ảnh"`.

- [ ] **Step 1: Viết test lỗi**

Thêm vào `test_folder_ops.py`, ngay sau class `MergeTest`:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.CleanupTest -v`
Expected: ERROR `AttributeError: ... 'find_empty_folders'`

- [ ] **Step 3: Viết code**

Thêm vào `folder_ops.py`, ngay sau `merge_folders`:

```python
JUNK_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}


def is_junk(name: str) -> bool:
    return name.lower() in JUNK_FILES


def _rel_key(path: Path, base: Path) -> list:
    return [natural_key(part) for part in Path(path).relative_to(base).parts]


def find_empty_folders(base: Path) -> list[Path]:
    """Folder không có file (trừ file rác) và mọi folder con cũng rỗng; chỉ trả cấp cao nhất, không gồm base."""
    base = Path(base)
    found: list[Path] = []

    def check(folder: Path) -> bool:
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:
            return False
        subfolders = [Path(e.path) for e in entries if e.is_dir(follow_symlinks=False)]
        empty_subs = [s for s in subfolders if check(s)]  # gọi check cho mọi folder con
        empty = len(empty_subs) == len(subfolders) and all(
            is_junk(e.name) for e in entries if not e.is_dir(follow_symlinks=False)
        )
        if not empty or same_path(folder, base):
            found.extend(empty_subs)
        return empty

    check(base)
    return sorted(found, key=lambda p: _rel_key(p, base))


def find_single_image_folders(base: Path) -> list[tuple[Path, Path]]:
    """(folder, ảnh): đúng 1 ảnh, không có folder con, file khác chỉ là file đi kèm hoặc file rác."""
    found = []
    for folder in all_folders(base):
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:
            continue
        if any(e.is_dir() for e in entries):
            continue
        images = [Path(e.path) for e in entries if is_image(Path(e.name))]
        if len(images) != 1:
            continue
        stem = images[0].stem
        if all(Path(e.name).stem == stem or is_junk(e.name) for e in entries):
            found.append((folder, images[0]))
    return found


def flatten_folders(items, base: Path) -> Report:
    """Chuyển ảnh (kèm file đi kèm) ra folder cha, bỏ file rác, xóa folder đã rỗng. Một Report cho cả lượt."""
    report = Report("move", Path(base), label=f"Gỡ {len(items)} folder 1 ảnh")
    for folder, image in items:
        part = transfer([image], folder.parent, "move")
        report.done += part.done
        report.renamed += part.renamed
        report.identical += part.identical
        report.errors += part.errors
        if part.errors:
            continue
        try:
            with os.scandir(folder) as it:
                junk = [Path(e.path) for e in it if e.is_file() and is_junk(e.name)]
            for path in junk:
                trash(path)
            folder.rmdir()
        except OSError as e:
            report.errors.append(f"{folder}: chưa xóa được folder ({e})")
    return report
```

- [ ] **Step 4: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/folder_ops.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add empty-folder and single-image-folder cleanup

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Cây đệ quy; Split, Folder mới, Merge, dialog chuyển theo folder cha (`manager_folder3.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/manager_folder3.py`:
  - trong `FolderTree`: `populate`, `refresh`, `set_thumb_mode`, `_load_children`, `_drop_folder`; thêm `_folder_item`, `_image_item`, `_children`, `_all_items`;
  - `TransferDialog.__init__`, `_fill`, `_new_folder`;
  - trong `MainWindow`: `split`, `new_folder`, `merge`; thêm `suggest_name`, `parent_for`, `_last_subfolder_name`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm vào `UiSmokeTest`.

**Interfaces:**
- Consumes: `count_images_deep`, `all_folders` (Task 2); `validate_template`, `next_template_name` (Task 1).
- Produces:
  - `MainWindow.suggest_name(parent: Path, sample: str) -> str`: dùng `settings["folder_template"]` nếu hợp lệ, không thì `next_folder_name`.
  - `MainWindow.parent_for(folder: Path | None) -> Path`: folder cha để tạo folder mới; `self.base` nếu `folder` là folder chính hoặc `None`.
  - `MainWindow.split(pane, name: str | None = None)`: có `name` thì không mở dialog.
  - `FolderTree._all_items()`: generator mọi item đã nạp.
  - `UiSmokeTest.make_png(path: Path)`: helper tạo PNG 8×8.

- [ ] **Step 1: Viết test lỗi**

Thêm vào class `UiSmokeTest`, ngay sau `tree_rows`:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.UiSmokeTest -v`
Expected: FAIL / ERROR ở các test mới (ví dụ `('Group_1', '2') != ('Group_1', '2 (+1)')`, `AttributeError: 'MainWindow' object has no attribute 'parent_for'`).

- [ ] **Step 3: Viết code cây**

Trong `FolderTree`, thay `populate`, `refresh`, `set_thumb_mode`, `_load_children`, `_apply_icon` bằng:

```python
    def _folder_item(self, folder: Path) -> QTreeWidgetItem:
        direct, deep = ops.count_images(folder), ops.count_images_deep(folder)
        # ponytail: đếm đồng bộ, cây hàng chục nghìn folder thì chuyển sang đếm ở luồng nền
        item = QTreeWidgetItem([folder.name, f"{direct} (+{deep})" if deep else str(direct)])
        item.setData(0, PATH_ROLE, str(folder))
        item.setData(0, KIND_ROLE, "folder")
        item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        return item

    def _image_item(self, path: Path) -> QTreeWidgetItem:
        item = QTreeWidgetItem([path.name])
        item.setData(0, PATH_ROLE, str(path))
        item.setData(0, KIND_ROLE, "image")
        item.setToolTip(0, path.name)
        self._thumb_items.setdefault(str(path), []).append(item)
        self._apply_icon(item)
        return item

    def _children(self, folder: Path) -> list[QTreeWidgetItem]:
        """Folder con trước, ảnh sau, đều natural sort."""
        try:
            folders, images = ops.list_subfolders(folder), ops.list_images(folder)
        except OSError:
            return []
        return [self._folder_item(f) for f in folders] + [self._image_item(p) for p in images]

    def _all_items(self):
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            yield item
            stack.extend(item.child(i) for i in range(item.childCount()))

    def populate(self):
        self.clear()
        self._thumb_items.clear()
        if self.win.base is None:
            return
        self.addTopLevelItems(self._children(self.win.base))
        self.resizeColumnToContents(0)

    def refresh(self):
        expanded = {item.data(0, PATH_ROLE) for item in self._all_items() if item.isExpanded()}
        self.populate()
        # Mở cha trước, nạp con ngay (không trông vào signal itemExpanded), rồi mới xét tới con.
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item.data(0, PATH_ROLE) in expanded:
                self._load_children(item)
                item.setExpanded(True)
                stack.extend(item.child(i) for i in range(item.childCount()))

    def set_thumb_mode(self, on: bool):
        self.thumb_mode = on
        self.setIconSize(QSize(TREE_THUMB, TREE_THUMB) if on else QSize(16, 16))
        for item in self._all_items():
            if item.data(0, KIND_ROLE) == "image":
                self._apply_icon(item)

    def _load_children(self, item: QTreeWidgetItem):
        if item.data(0, KIND_ROLE) != "folder" or item.data(0, LOADED_ROLE):
            return
        item.setData(0, LOADED_ROLE, True)
        item.addChildren(self._children(Path(item.data(0, PATH_ROLE))))
        item.setChildIndicatorPolicy(QTreeWidgetItem.DontShowIndicatorWhenChildless)

    def _apply_icon(self, item: QTreeWidgetItem):
        if not self.thumb_mode:
            item.setIcon(0, QIcon())
            return
        pix = self.win.loader.get(Path(item.data(0, PATH_ROLE)), TREE_THUMB)
        item.setIcon(0, QIcon(pix) if pix is not None else QIcon())
```

Thay `_drop_folder`. Ảnh ở cấp gốc không có item cha, nên lấy folder chứa ảnh từ đường dẫn:

```python
    def _drop_folder(self, event) -> Path | None:
        item = self.itemAt(event.pos())
        if item is None:
            return None
        path = Path(item.data(0, PATH_ROLE))
        return path.parent if item.data(0, KIND_ROLE) == "image" else path
```

`_double_clicked` giữ nguyên: ảnh mở `path.parent`, nên ảnh ở cấp gốc mở folder chính.

- [ ] **Step 4: Viết code folder cha cho MainWindow**

Thêm vào `MainWindow`, ngay trước `_split_active`:

```python
    def parent_for(self, folder: Path | None) -> Path:
        """Folder cha để tạo folder anh em; folder chính thì tạo bên trong nó."""
        if folder is None or ops.same_path(folder, self.base):
            return self.base
        return folder.parent

    def _last_subfolder_name(self, parent: Path) -> str:
        subfolders = ops.list_subfolders(parent)
        return subfolders[-1].name if subfolders else "001"

    def suggest_name(self, parent: Path, sample: str) -> str:
        tokens = self.settings.get("folder_template")
        if ops.validate_template(tokens, allow_stem=False) is None:
            return ops.next_template_name(parent, tokens)
        return ops.next_folder_name(parent, sample)
```

Thay `split` và `new_folder`:

```python
    def split(self, pane: FolderPane, name: str | None = None):
        paths = pane.selected_paths()
        if not paths or self.base is None or pane.folder is None:
            self.say("Chọn ảnh cần tách trước.")
            return
        parent = self.parent_for(pane.folder)
        if name is None:
            sample = self._last_subfolder_name(parent) if ops.same_path(pane.folder, self.base) else pane.folder.name
            dialog = NameDialog(self, parent, self.suggest_name(parent, sample), "Tách ra folder mới")
            if dialog.exec_() != QDialog.Accepted:
                return
            folder = dialog.folder
        else:
            folder = ops.create_folder(parent, name)
        self.log(f"Tạo folder: {folder.name}")
        self.request_transfer(paths, folder, "move", confirm=False)

    def new_folder(self):
        if self.base is None:
            return
        items = self.tree.selectedItems()
        path = Path(items[0].data(0, PATH_ROLE)) if items else None
        parent = path.parent if path is not None else self.base
        sample = path.name if path is not None and path.is_dir() else self._last_subfolder_name(parent)
        dialog = NameDialog(self, parent, self.suggest_name(parent, sample), "Folder mới")
        if dialog.exec_() == QDialog.Accepted:
            self.say(f"Tạo folder: {dialog.folder.name}")
            self.refresh_all()
```

Trong `merge`, thêm ngay sau `if len(folders) < 2: return`:

```python
        if any(not ops.same_path(f.parent, folders[0].parent) for f in folders):
            self.say("Chỉ gộp được các folder cùng cấp.")
            return
```

- [ ] **Step 5: Viết code TransferDialog liệt kê mọi cấp**

Trong `TransferDialog.__init__`, thay dòng `self.counts = {...}` bằng:

```python
        self.base = win.base
        self.counts = {f: ops.count_images(f) for f in [win.base] + ops.all_folders(win.base)}
```

Thay `_fill` và `_new_folder`, rồi thêm 2 helper:

```python
    def _label(self, folder: Path) -> str:
        return "(folder chính)" if ops.same_path(folder, self.base) else str(folder.relative_to(self.base))

    def _sort_key(self, folder: Path) -> list:
        return [ops.natural_key(part) for part in folder.relative_to(self.base).parts]

    def _fill(self):
        text = self.filter.text().lower()
        self.list.clear()
        for folder, count in self.counts.items():
            label = self._label(folder)
            if text not in label.lower():
                continue
            is_source = ops.same_path(folder, self.source)
            item = QListWidgetItem(f"{label}  ({count})" + ("  — nguồn" if is_source else ""))
            item.setData(PATH_ROLE, str(folder))
            if is_source:
                item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)

    def _new_folder(self):
        parent = self.win.parent_for(self.source)
        dialog = NameDialog(self, parent, self.win.suggest_name(parent, self.source.name), "Folder mới")
        if dialog.exec_() != QDialog.Accepted:
            return
        self.counts[dialog.folder] = 0
        self.counts = dict(sorted(self.counts.items(), key=lambda kv: self._sort_key(kv[0])))
        self.filter.clear()
        self._fill()
        for i in range(self.list.count()):
            if ops.same_path(Path(self.list.item(i).data(PATH_ROLE)), dialog.folder):
                self.list.setCurrentRow(i)
```

- [ ] **Step 6: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS, gồm `test_tree_lists_folders_in_natural_order_with_counts` cũ.

- [ ] **Step 7: Commit**

```bash
git add manager_image/030_managerFolder/manager_folder3.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Show nested folders and images in tree; create and merge within parent

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Menu bar với phím tắt (`manager_folder3.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/manager_folder3.py`:
  - trong `MainWindow.__init__`: thay khối toolbar và `_action`;
  - thêm `_build_menus`, `_update_actions`, `focused_images`, `_tree_has_focus`, `merge_selected`, `toggle_tree_mode`, `toggle_dock_mode`;
  - sửa `delete_selected`, `set_base`, `refresh_all`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm vào `UiSmokeTest`; `new_window` nhận `settings_file`.

**Interfaces:**
- Consumes: các slot có sẵn của `MainWindow`.
- Produces:
  - `MainWindow.acts: dict[str, QAction]`. Khóa: `pick_base`, `refresh`, `quit`, `undo`, `trash`, `new_folder`, `split`, `merge`, `copy_to`, `move_to`, `tree_mode`, `dock_mode`, `log`.
  - `MainWindow.menus: dict[str, QMenu]`. Khóa: `file`, `edit`, `folder`, `image`, `cleanup`, `view`.
  - `MainWindow._menu_items() -> list[tuple[str, str, list]]`: bảng menu. Task 7 và 8 sửa bảng này để thêm mục.
  - `MainWindow.focused_images() -> list[Path]`
  - `MainWindow._tree_has_focus() -> bool`
  - Hằng module `ALWAYS_ON = {"pick_base", "quit", "undo", "tree_mode", "dock_mode", "log"}`.

- [ ] **Step 1: Viết test lỗi**

Trong `UiSmokeTest`, thay `new_window`:

```python
    def new_window(self, settings_file=None):
        win = self.ui.MainWindow(settings_file=settings_file or self.settings_file)
        self.addCleanup(self.close_window, win)
        return win
```

Thêm các test:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.UiSmokeTest -v`
Expected: ERROR `AttributeError: 'MainWindow' object has no attribute 'acts'`

- [ ] **Step 3: Viết code**

Thêm hằng `ALWAYS_ON`, ngay sau `LOADED_ROLE = Qt.UserRole + 2`:

```python
ALWAYS_ON = {"pick_base", "quit", "undo", "tree_mode", "dock_mode", "log"}  # các mục dùng được khi chưa chọn folder chính
```

Trong `MainWindow.__init__`, thay đoạn từ `toolbar = self.addToolBar("Chính")` đến hết dòng `self._action(None, "Đưa vào Thùng rác", ...)` bằng:

```python
        self._build_menus()
        toolbar = self.addToolBar("Chính")
        toolbar.setObjectName("main_toolbar")
        toolbar.setMovable(False)
        toolbar.addAction(self.acts["pick_base"])
        self.lbl_base = QLabel("  (chưa chọn folder chính)  ")
        toolbar.addWidget(self.lbl_base)
        toolbar.addAction(self.acts["refresh"])
        toolbar.addAction(self.acts["undo"])
```

Ở cuối `__init__`, sau khối `last = self.settings.get("last_base") ...`, thêm:

```python
        self._update_actions()
```

Xóa method `_action`, thay bằng:

```python
    def _menu_items(self) -> list[tuple[str, str, list]]:
        """(khóa menu, tiêu đề, mục). Mỗi mục là (khóa action, chữ, phím tắt, slot); None là đường kẻ."""
        return [
            ("file", "Tệp", [
                ("pick_base", "Chọn folder chính…", "Ctrl+O", self.pick_base),
                ("refresh", "Làm mới", "F5", self.refresh_all),
                None,
                ("quit", "Thoát", "Ctrl+Q", self.close),
            ]),
            ("edit", "Sửa", [
                ("undo", "Hoàn tác", "Ctrl+Z", self.undo_last),
                ("trash", "Đưa vào Thùng rác", "Delete", self.delete_selected),
            ]),
            ("folder", "Folder", [
                ("new_folder", "Folder mới…", "Ctrl+Shift+N", self.new_folder),
                ("split", "Tách ra folder mới…", "Ctrl+N", self._split_active),
                ("merge", "Merge folder đã chọn", "Ctrl+M", self.merge_selected),
            ]),
            ("image", "Ảnh", [
                ("copy_to", "Copy tới…", "Ctrl+Shift+C", lambda: self.ask_transfer(self.focused_images(), "copy")),
                ("move_to", "Move tới…", "Ctrl+Shift+M", lambda: self.ask_transfer(self.focused_images(), "move")),
            ]),
            ("cleanup", "Dọn dẹp", []),
            ("view", "Xem", [
                ("tree_mode", "Cây: Thumb/Tên", "Ctrl+T", self.toggle_tree_mode),
                ("dock_mode", "Docker: Lưới/Ảnh đơn", "Ctrl+G", self.toggle_dock_mode),
            ]),
        ]

    def _build_menus(self):
        self.acts: dict[str, QAction] = {}
        self.menus: dict[str, QMenu] = {}
        for menu_key, title, items in self._menu_items():
            menu = self.menuBar().addMenu(title)
            self.menus[menu_key] = menu
            for item in items:
                if item is None:
                    menu.addSeparator()
                    continue
                key, text, shortcut, slot = item
                action = QAction(text, self)
                if shortcut:
                    action.setShortcut(shortcut)
                action.triggered.connect(slot)
                menu.addAction(action)
                self.acts[key] = action
        log = self.log_dock.toggleViewAction()
        log.setText("Hiện/ẩn Log")
        log.setShortcut("Ctrl+L")
        self.menus["view"].addAction(log)
        self.acts["log"] = log

    def _update_actions(self):
        for key, action in self.acts.items():
            if key not in ALWAYS_ON:
                action.setEnabled(self.base is not None)

    def _tree_has_focus(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and (focus is self.tree or self.tree.isAncestorOf(focus))

    def focused_images(self) -> list[Path]:
        if self._tree_has_focus():
            return self.tree.selected_images()
        return self.active.pane.selected_paths() if self.active else []

    def merge_selected(self):
        folders = self.tree.selected_folders()
        if len(folders) < 2:
            self.say("Chọn ≥ 2 folder trong cây để merge.")
            return
        self.merge(folders)

    def toggle_tree_mode(self):
        self._set_tree_mode(not self.tree.thumb_mode)

    def toggle_dock_mode(self):
        if self.active is not None:
            self.active.pane.toggle_mode()
```

Thay `delete_selected`:

```python
    def delete_selected(self):
        self.delete_paths(self.focused_images())
```

Trong `set_base`, thêm `self._update_actions()` ngay sau `self.tree.populate()`. Trong `refresh_all`, ở nhánh `if not self.base.is_dir():`, thêm `self._update_actions()` ngay trước `return`.

Lưu ý: `self.lbl_base` được tạo sau `_build_menus` nhưng trước `set_base`, nên thứ tự trên đúng. Hai menu `cleanup` (rỗng) và các mục đổi tên sẽ được Task 7 và 8 thêm.

- [ ] **Step 4: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/manager_folder3.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add menu bar with shortcuts

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: Mẫu tên, F2, đánh số lại folder, đổi tên ảnh hàng loạt (`manager_folder3.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/manager_folder3.py`:
  - import thêm `QSpinBox`, `QTableWidget`, `QTableWidgetItem`;
  - hằng `TAG_LABELS`, `DEFAULT_TEMPLATES`; helper `preview_rows`;
  - class `TemplateEditor`, `RenameDialog`, `TextDialog`;
  - trong `MainWindow`: `template`, `rename_items`, `_follow_renames`, `rename_one`, `rename_selected`, `_rename_target`, `edit_folder_template`, `renumber_folders`, `batch_rename_images`; sửa `undo_last` và `_menu_items`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm vào `UiSmokeTest`.

**Interfaces:**
- Consumes:
  - `validate_template`, `next_template_name` (Task 1);
  - `rename_paths`, `single_rename_pairs`, `image_rename_pairs`, `folder_rename_pairs`, `rename_conflicts`, `Report.label` (Task 3);
  - `acts`, `_menu_items`, `_tree_has_focus` (Task 6).
- Produces:
  - `DEFAULT_TEMPLATES: dict[str, list[dict]]`, khóa `folder_template` và `image_template`.
  - `RenameDialog(parent, title, tokens, kind, preview)`:
    - `kind` là `"folder"` hoặc `"image"`;
    - `preview(tokens) -> list[tuple[str, str, bool]]`;
    - thuộc tính `.editor`, `.buttons`; method `.tokens()`.
  - `TemplateEditor._insert(tag)`
  - `MainWindow.template(key) -> list[dict]`
  - `MainWindow.rename_items(pairs, label)`
  - `MainWindow.rename_one(path, name)`
  - action mới: `rename` (F2), `folder_format`, `renumber`, `batch_rename`.

- [ ] **Step 1: Viết test lỗi**

Thêm vào `UiSmokeTest`:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.UiSmokeTest -v`
Expected: ERROR `AttributeError: 'MainWindow' object has no attribute 'rename_one'`

- [ ] **Step 3: Viết code dialog**

Thêm `QSpinBox`, `QTableWidget`, `QTableWidgetItem` vào khối import `PyQt5.QtWidgets`. Giữ thứ tự chữ cái:
- `QSpinBox` đứng sau `QSizePolicy`;
- `QTableWidget` và `QTableWidgetItem` đứng sau `QStyledItemDelegate`.

Thêm, ngay sau hằng `ALWAYS_ON`:

```python
TAG_LABELS = {"text": "Chữ", "parent": "Folder cha", "date": "Ngày", "stem": "Tên gốc", "num": "Số"}
DEFAULT_TEMPLATES = {
    "folder_template": [{"tag": "text", "value": "Group"}, {"tag": "num", "width": 1}],
    "image_template": [{"tag": "parent"}, {"tag": "num", "width": 3}],
}
```

Thêm vào phần "Tiện ích", ngay sau `report_details`:

```python
def preview_rows(pairs) -> list[tuple[str, str, bool]]:
    """Dòng (tên cũ, tên mới, bị trùng/sai) cho bảng xem trước; bỏ dòng không đổi tên."""
    bad = {str(p) for p in ops.rename_conflicts(pairs)}
    return [(old.name, new.name, str(new) in bad) for old, new in pairs if str(old) != str(new)]
```

Thêm vào phần "Dialog", ngay sau class `TransferDialog`:

```python
class TemplateEditor(QWidget):
    """Hàng nút tag + hàng chip. Tag mới chèn trước tag Số; tag Số luôn ở cuối, không xóa được."""

    changed = pyqtSignal()

    def __init__(self, tokens: list[dict], kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._tokens = [dict(t) for t in tokens]
        buttons = QHBoxLayout()
        buttons.addWidget(QLabel("Thêm tag:"))
        for tag in ("text", "parent", "date") + (("stem",) if kind == "image" else ()):
            button = QPushButton(TAG_LABELS[tag])
            button.clicked.connect(lambda _checked=False, t=tag: self._insert(t))
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.chips = QHBoxLayout()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(buttons)
        layout.addLayout(self.chips)
        self._rebuild()

    def tokens(self) -> list[dict]:
        return [dict(t) for t in self._tokens]

    def _insert(self, tag: str):
        token = {"tag": "text", "value": "Group"} if tag == "text" else {"tag": tag}
        self._tokens.insert(len(self._tokens) - 1, token)
        self._rebuild()

    def _move(self, i: int, delta: int):
        j = i + delta
        if 0 <= j < len(self._tokens) - 1:
            self._tokens[i], self._tokens[j] = self._tokens[j], self._tokens[i]
            self._rebuild()

    def _remove(self, i: int):
        del self._tokens[i]
        self._rebuild()

    def _set(self, token: dict, key: str, value):
        token[key] = value
        self.changed.emit()

    def _rebuild(self):
        while self.chips.count():
            widget = self.chips.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        for i, token in enumerate(self._tokens):
            self.chips.addWidget(self._chip(i, token))
        self.chips.addStretch(1)
        self.changed.emit()

    def _chip(self, i: int, token: dict) -> QFrame:
        chip = QFrame()
        chip.setFrameShape(QFrame.StyledPanel)
        row = QHBoxLayout(chip)
        row.setContentsMargins(4, 2, 4, 2)
        row.addWidget(QLabel(TAG_LABELS.get(token.get("tag"), "?")))
        if token.get("tag") == "num":
            spin = QSpinBox()
            spin.setRange(1, 4)
            spin.setValue(token.get("width", 1) if token.get("width") in (1, 2, 3, 4) else 1)
            spin.valueChanged.connect(lambda value, t=token: self._set(t, "width", value))
            row.addWidget(spin)
            return chip
        if token.get("tag") == "text":
            edit = QLineEdit(str(token.get("value", "")))
            edit.setFixedWidth(90)
            edit.textChanged.connect(lambda text, t=token: self._set(t, "value", text))
            row.addWidget(edit)
        for text, slot in (("◀", lambda: self._move(i, -1)), ("▶", lambda: self._move(i, 1)), ("×", lambda: self._remove(i))):
            button = QToolButton(text=text)
            button.clicked.connect(slot)
            row.addWidget(button)
        return chip


class RenameDialog(QDialog):
    """Sửa mẫu tên và xem trước bảng tên cũ → tên mới; OK bị khóa khi mẫu sai hoặc có tên trùng."""

    def __init__(self, parent, title: str, tokens: list[dict], kind: str, preview):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.preview = preview
        self.editor = TemplateEditor(tokens, kind)
        self.error = QLabel()
        self.error.setStyleSheet("color:#c62828")
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Tên cũ", "Tên mới"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.editor)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)
        self.resize(680, 480)
        self.editor.changed.connect(self._update)
        self._update()

    def tokens(self) -> list[dict]:
        return self.editor.tokens()

    def _update(self):
        tokens = self.editor.tokens()
        error = ops.validate_template(tokens, allow_stem=self.editor.kind == "image")
        rows = [] if error else self.preview(tokens)
        bad = sum(1 for _old, _new, is_bad in rows if is_bad)
        if error is None and bad:
            error = f"{bad} tên bị trùng hoặc không hợp lệ."
        self.error.setText(error or "")
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(error is None)
        self.table.setRowCount(len(rows))
        for r, (old, new, is_bad) in enumerate(rows):
            for c, text in enumerate((old, new)):
                cell = QTableWidgetItem(text)
                if is_bad:
                    cell.setForeground(QColor("#c62828"))
                self.table.setItem(r, c, cell)


class TextDialog(QDialog):
    """Hỏi một dòng chữ; check(text) trả lý do lỗi hoặc None, lỗi hiện ngay trong dialog."""

    def __init__(self, parent, title: str, label: str, text: str, check):
        super().__init__(parent)
        self.check, self.value = check, ""
        self.setWindowTitle(title)
        self.edit = QLineEdit(text)
        self.edit.selectAll()
        self.error = QLabel()
        self.error.setStyleSheet("color:#c62828")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(label))
        layout.addWidget(self.edit)
        layout.addWidget(self.error)
        layout.addWidget(buttons)

    def accept(self):
        text = self.edit.text().strip()
        error = self.check(text)
        if error:
            self.error.setText(error)
            return
        self.value = text
        super().accept()
```

- [ ] **Step 4: Viết code MainWindow**

Thêm vào `MainWindow`, ngay trước `delete_paths`:

```python
    def template(self, key: str) -> list[dict]:
        tokens = self.settings.get(key)
        if ops.validate_template(tokens, allow_stem=key == "image_template") is None:
            return [dict(t) for t in tokens]
        return [dict(t) for t in DEFAULT_TEMPLATES[key]]

    def _save_template(self, key: str, tokens: list[dict]):
        self.settings[key] = tokens
        self._save_settings()

    def _follow_renames(self, moves):
        """Docker đang mở folder bị đổi tên (hoặc nằm trong folder đó) trỏ sang đường dẫn mới.

        Không kiểm tra is_dir: khi undo, tên tạm ở giữa đã biến mất. Cặp là file thì không bao giờ là tiền tố
        của đường dẫn folder, nên relative_to tự loại.
        """
        for old, new in moves:
            for dock in self.docks:
                folder = dock.pane.folder
                if folder is None:
                    continue
                try:
                    rest = folder.relative_to(old)
                except ValueError:
                    continue
                dock.pane.folder = new / rest

    def rename_items(self, pairs, label: str):
        bad = ops.rename_conflicts(pairs)
        if bad:
            self.say(f"Không đổi tên: {bad[0].name} bị trùng hoặc không hợp lệ.")
            return
        report = ops.rename_paths(pairs, label)
        self._follow_renames(report.done)
        self.finish_report(report, label)

    def rename_one(self, path: Path, name: str):
        pairs = ops.single_rename_pairs(path, name)
        shown = name.strip() if path.is_dir() else name.strip() + path.suffix
        self.rename_items(pairs, f"Đổi tên {path.name} → {shown}")

    def _rename_target(self) -> Path | None:
        if self._tree_has_focus():
            items = self.tree.selectedItems()
            return Path(items[0].data(0, PATH_ROLE)) if len(items) == 1 else None
        paths = self.active.pane.selected_paths() if self.active else []
        return paths[0] if len(paths) == 1 else None

    def rename_selected(self):
        path = self._rename_target()
        if path is None:
            self.say("Chọn đúng một folder hoặc một ảnh để đổi tên.")
            return
        old = path.name if path.is_dir() else path.stem

        def check(name: str) -> str | None:
            if name == old:
                return "Tên chưa đổi."
            try:
                pairs = ops.single_rename_pairs(path, name)
            except ValueError as e:
                return str(e)
            return "Tên đã có." if ops.rename_conflicts(pairs) else None

        dialog = TextDialog(self, "Đổi tên", f"Tên mới cho {path.name}:", old, check)
        if dialog.exec_() == QDialog.Accepted:
            self.rename_one(path, dialog.value)

    def edit_folder_template(self):
        base = self.base
        dialog = RenameDialog(
            self, "Đặt format tên folder", self.template("folder_template"), "folder",
            lambda tokens: [("Folder tiếp theo", ops.next_template_name(base, tokens), False)],
        )
        if dialog.exec_() == QDialog.Accepted:
            self._save_template("folder_template", dialog.tokens())
            self.say("Đã lưu format tên folder.")

    def renumber_folders(self):
        folders = self.tree.selected_folders() or ops.list_subfolders(self.base)
        if not folders:
            self.say("Không có folder để đánh số.")
            return
        if any(not ops.same_path(f.parent, folders[0].parent) for f in folders):
            self.say("Chỉ đánh số được các folder cùng cấp.")
            return
        dialog = RenameDialog(
            self, f"Đánh số lại {len(folders)} folder", self.template("folder_template"), "folder",
            lambda tokens: preview_rows(ops.folder_rename_pairs(folders, tokens)),
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        self._save_template("folder_template", dialog.tokens())
        self.rename_items(ops.folder_rename_pairs(folders, dialog.tokens()), f"Đánh số lại {len(folders)} folder")

    def batch_rename_images(self):
        if self.active is None or self.active.pane.folder is None:
            self.say("Mở một folder vào docker trước.")
            return
        pane = self.active.pane
        images = pane.selected_grid_paths() or list(pane.paths)
        if not images:
            self.say("Folder không có ảnh.")
            return
        dialog = RenameDialog(
            self, f"Đổi tên {len(images)} ảnh", self.template("image_template"), "image",
            lambda tokens: preview_rows(ops.image_rename_pairs(images, tokens)),
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        self._save_template("image_template", dialog.tokens())
        self.rename_items(ops.image_rename_pairs(images, dialog.tokens()), f"Đổi tên {len(images)} ảnh")
```

Thay `undo_last`:

```python
    def undo_last(self):
        if not self.undo_stack:
            self.say("Không có thao tác để hoàn tác.")
            return
        report = self.undo_stack.pop()
        notes = ops.undo(report)
        self._follow_renames([(target, source) for source, target in reversed(report.done)])
        if report.mode == "move" and report.identical:
            notes.append(f"{len(report.identical)} file trùng hệt đã ở Thùng rác, không khôi phục.")
        verb = "Copy" if report.mode == "copy" else "Move"
        what = report.label or f"{verb} {len(report.done)} file → {report.dest.name}"
        self.say(f"Đã hoàn tác: {what}")
        if notes:
            QMessageBox.information(self, "Hoàn tác", "\n".join(notes))
        self.refresh_all()
```

Trong `_menu_items`, thêm các mục mới:
- `edit`: chèn `("rename", "Đổi tên…", "F2", self.rename_selected),` giữa `undo` và `trash`.
- `folder`: thêm vào cuối danh sách:
  ```python
                None,
                ("folder_format", "Đặt format tên folder…", "", self.edit_folder_template),
                ("renumber", "Đánh số lại folder…", "", self.renumber_folders),
  ```
- `image`: thêm vào cuối danh sách:
  ```python
                None,
                ("batch_rename", "Đổi tên hàng loạt…", "", self.batch_rename_images),
  ```

Trong `FolderTree._menu`, nhánh folder, thêm `menu.addAction("Đổi tên…", self.win.rename_selected)` ngay trước `menu.addSeparator()`. Nhánh ảnh làm giống hệt. Trong `FolderPane.show_menu`, thêm `menu.addAction("Đổi tên…", self.win.rename_selected)` ngay sau dòng "Tách ra folder mới…".

- [ ] **Step 5: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS

- [ ] **Step 6: Commit**

```bash
git add manager_image/030_managerFolder/manager_folder3.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add name templates, F2 rename, folder renumber and batch image rename

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Menu Dọn dẹp (`manager_folder3.py`)

**Files:**
- Modify: `manager_image/030_managerFolder/manager_folder3.py`:
  - thêm class `CleanupDialog`;
  - trong `MainWindow`: `_rel`, `clean_empty_folders`, `trash_empty`, `flatten_single_folders`, `flatten`; sửa `_menu_items`.
- Test: `manager_image/030_managerFolder/test_folder_ops.py`: thêm vào `UiSmokeTest`.

**Interfaces:**
- Consumes: `find_empty_folders`, `find_single_image_folders`, `flatten_folders` (Task 4); `finish_report`, `_menu_items` (Task 6).
- Produces:
  - `CleanupDialog(parent, title, rows: list[str])` có method `.checked() -> list[int]`.
  - `MainWindow.trash_empty(folders: list[Path])`
  - `MainWindow.flatten(items: list[tuple[Path, Path]])`
  - action mới: `clean_empty`, `flatten_single`.

- [ ] **Step 1: Viết test lỗi**

Thêm vào `UiSmokeTest`:

```python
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
```

- [ ] **Step 2: Chạy test, phải fail**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops.UiSmokeTest -v`
Expected: ERROR `AttributeError: 'MainWindow' object has no attribute 'trash_empty'`

- [ ] **Step 3: Viết code**

Thêm vào phần "Dialog", ngay sau class `TextDialog`:

```python
class CleanupDialog(QDialog):
    """Danh sách có ô tick (tick sẵn tất cả); OK trả các dòng đang tick qua checked()."""

    def __init__(self, parent, title: str, rows: list[str]):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.list = QListWidget()
        for text in rows:
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list.addItem(item)
        all_button = QPushButton("Chọn hết")
        all_button.clicked.connect(lambda: self.set_all(True))
        none_button = QPushButton("Bỏ hết")
        none_button.clicked.connect(lambda: self.set_all(False))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(all_button)
        row.addWidget(none_button)
        row.addStretch(1)
        row.addWidget(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Bỏ tick những mục muốn giữ:"))
        layout.addWidget(self.list, 1)
        layout.addLayout(row)
        self.resize(520, 480)

    def set_all(self, on: bool):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def checked(self) -> list[int]:
        return [i for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.Checked]
```

Thêm vào `MainWindow`, ngay trước `undo_last`:

```python
    def _rel(self, path: Path) -> str:
        return str(path.relative_to(self.base))

    def clean_empty_folders(self):
        folders = ops.find_empty_folders(self.base)
        if not folders:
            self.say("Không có folder rỗng.")
            return
        dialog = CleanupDialog(self, f"Xóa {len(folders)} folder rỗng", [self._rel(f) for f in folders])
        if dialog.exec_() == QDialog.Accepted:
            self.trash_empty([folders[i] for i in dialog.checked()])

    def trash_empty(self, folders: list[Path]):
        errors = []
        for folder in folders:
            try:
                ops.trash(folder)
            except OSError as e:
                errors.append(str(e))
        self.say(f"Đã đưa {len(folders) - len(errors)} folder rỗng vào Thùng rác.")
        for error in errors:
            self.log(error)
        if errors:
            QMessageBox.warning(self, "Lỗi", "\n".join(errors[:40]))
        self.refresh_all()

    def flatten_single_folders(self):
        items = ops.find_single_image_folders(self.base)
        if not items:
            self.say("Không có folder chỉ có 1 ảnh.")
            return
        rows = [f"{self._rel(folder)} → {image.name}" for folder, image in items]
        dialog = CleanupDialog(self, f"Gỡ {len(items)} folder chỉ có 1 ảnh", rows)
        if dialog.exec_() == QDialog.Accepted:
            self.flatten([items[i] for i in dialog.checked()])

    def flatten(self, items: list[tuple[Path, Path]]):
        if not items:
            return
        report = ops.flatten_folders(items, self.base)
        self.finish_report(report, report.label)
```

Trong `_menu_items`, thay `("cleanup", "Dọn dẹp", []),` bằng:

```python
            ("cleanup", "Dọn dẹp", [
                ("clean_empty", "Xóa folder rỗng…", "", self.clean_empty_folders),
                ("flatten_single", "Gỡ folder chỉ có 1 ảnh…", "", self.flatten_single_folders),
            ]),
```

- [ ] **Step 4: Chạy toàn bộ test, phải pass**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS

- [ ] **Step 5: Commit**

```bash
git add manager_image/030_managerFolder/manager_folder3.py manager_image/030_managerFolder/test_folder_ops.py
git commit -m "Add cleanup menu: trash empty folders, flatten single-image folders

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: README và kiểm tra cuối

**Files:**
- Modify: `manager_image/030_managerFolder/README.md`

- [ ] **Step 1: Cập nhật README**

Trong mục **Thao tác**, thay gạch đầu dòng "Mở folder vào docker" bằng:

```markdown
- **Cây folder:**
  - hiện folder con và ảnh ở mọi cấp, kể cả ảnh nằm thẳng trong folder chính;
  - cột #Ảnh ghi `3 (+12)`: 3 ảnh nằm trực tiếp, 12 ảnh trong các folder con.
- **Mở folder vào docker:**
  - double-click folder trong cây, hoặc kéo folder sang vùng bên phải;
  - double-click một ảnh thì mở folder chứa ảnh và nhảy tới ảnh đó;
  - tối đa 4 docker; khi đã đủ 4 thì folder mới thay folder của docker đang chọn.
```

Thay gạch "Tách ra folder mới" và "Merge" bằng:

```markdown
- **Tách ra folder mới** (Ctrl+N) và **Folder mới** (Ctrl+Shift+N):
  - folder mới nằm cạnh folder nguồn, cùng cha;
  - tên gợi ý theo format tên folder nếu đã đặt, nếu chưa thì lấy số lớn nhất cùng tiền tố + 1.
- **Merge** (Ctrl+M): chọn ≥ 2 folder **cùng cấp** trong cây.
  - Ảnh được dồn về folder có số nhỏ nhất.
  - Folder rỗng thì bị xóa; folder còn sót file thì app hỏi.
- **Format tên folder** (menu Folder): ghép các tag Chữ, Folder cha, Ngày và Số, nối bằng `_`. Tag Số luôn ở cuối.
- **Đổi tên** (F2):
  - đổi một folder hoặc một ảnh; ảnh thì file đi kèm đổi theo;
  - docker đang mở folder đó tự cập nhật.
- **Đánh số lại folder** (menu Folder) và **Đổi tên hàng loạt** ảnh (menu Ảnh):
  - chọn mẫu tag, xem bảng tên cũ → tên mới rồi OK;
  - tên trùng bị tô đỏ và không cho OK;
  - Ctrl+Z hoàn tác được.
- **Dọn dẹp:**
  - *Xóa folder rỗng*: folder không có file nào, không tính `Thumbs.db` / `desktop.ini`, sẽ được đưa vào Thùng rác. Thao tác này không có Ctrl+Z, lấy lại từ Thùng rác Windows.
  - *Gỡ folder chỉ có 1 ảnh*: ảnh và file đi kèm ra folder cha, rồi xóa folder. Ctrl+Z hoàn tác được.
```

Thay toàn bộ bảng **Phím tắt** bằng:

```markdown
| Phím | Tác dụng |
|---|---|
| Ctrl+O | Chọn folder chính |
| F5 | Làm mới |
| Ctrl+Q | Thoát |
| Ctrl+Z | Hoàn tác |
| F2 | Đổi tên |
| Delete | Đưa ảnh đang chọn vào Thùng rác |
| Ctrl+Shift+N | Folder mới |
| Ctrl+N | Tách ảnh đang chọn ra folder mới |
| Ctrl+M | Merge folder đang chọn |
| Ctrl+Shift+C / Ctrl+Shift+M | Copy tới… / Move tới… |
| Ctrl+T | Cây: Thumb/Tên |
| Ctrl+G | Docker: Lưới/Ảnh đơn |
| Ctrl+L | Hiện/ẩn Log |
| ←/→ | Ảnh trước/sau (chế độ ảnh đơn) |
| Ctrl khi thả | Copy thay vì Move |
```

Thêm vào cuối mục **Kiểm tra tay**:

```markdown
16. Tạo `Group_1/sub/a.png` và một ảnh nằm thẳng trong folder chính. F5:
    - `Group_1` hiện `2 (+1)`;
    - mở `Group_1` thấy `sub` trước các ảnh;
    - ảnh ở folder chính nằm cuối cây;
    - double-click ảnh đó thì mở folder chính vào docker.
17. Mở `Group_1/sub` vào docker, Ctrl+N: folder mới nằm trong `Group_1`, không nằm ở folder chính.
18. Menu Folder → Đặt format tên folder: thêm tag Ngày, đổi Số thành 2 chữ số, xem trước đổi theo. OK, rồi Ctrl+Shift+N: tên gợi ý theo format mới.
19. F2 trên một folder đang mở trong docker: docker đổi tiêu đề theo tên mới. Ctrl+Z: tên cũ quay lại.
20. Menu Folder → Đánh số lại folder: bảng xem trước đúng. Sửa mẫu cho trùng tên một folder ngoài danh sách thì dòng đỏ và OK bị khóa.
21. Menu Ảnh → Đổi tên hàng loạt: ảnh có `.txt` đi kèm thì `.txt` đổi theo. Ctrl+Z hoàn tác.
22. Tạo vài folder rỗng lồng nhau và một folder chỉ có `Thumbs.db`. Dọn dẹp → Xóa folder rỗng: chỉ hiện folder cấp cao nhất. Bỏ tick một dòng rồi OK: dòng đó còn lại, các folder khác vào Thùng rác.
23. Tạo `Group_2/one/x.png` + `x.txt`. Dọn dẹp → Gỡ folder chỉ có 1 ảnh: `x.png` và `x.txt` ra `Group_2`, folder `one` biến mất. Ctrl+Z: `one` quay lại.
```

- [ ] **Step 2: Chạy toàn bộ test**

Run: `cd manager_image/030_managerFolder && python -m unittest test_folder_ops -v`
Expected: toàn bộ PASS (41 test cũ + test mới, khoảng 80)

- [ ] **Step 3: Chạy thử app với bản copy dữ liệu mẫu**

Copy `D:\001_Personal_Proj\Comfy\ComfyResult\Krea2_2026_11_21\duplicate_groups` vào scratchpad. Mở app bằng lệnh dưới đây rồi chọn bản copy làm folder chính:

```
cd manager_image/030_managerFolder && python manager_folder3.py
```

Kiểm tra: không có traceback, menu đủ 6 mục, cây mở được. Đóng app.

- [ ] **Step 4: Commit**

```bash
git add manager_image/030_managerFolder/README.md
git commit -m "Update README for nested tree, menu bar, rename and cleanup

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
