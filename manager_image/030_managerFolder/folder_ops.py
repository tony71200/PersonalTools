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
