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
