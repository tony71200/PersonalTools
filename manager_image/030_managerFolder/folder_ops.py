"""Logic không dùng widget của Manager Folder v3: sắp xếp, tên folder, chuyển file, undo, settings."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import date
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


def grid_columns(width: int) -> int:
    return max(1, min(3, width // 400))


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


@dataclass
class Report:
    mode: str
    dest: Path
    done: list[tuple[Path, Path]] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)
    identical: list[Path] = field(default_factory=list)
    same_folder: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    label: str = ""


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
    if mode == "move" and Path(source).is_dir():
        try:
            os.rename(source, target)
        except OSError as e:
            return False, str(e)
        return True, ""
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
