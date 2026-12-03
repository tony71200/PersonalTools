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
    QSizePolicy, QSpinBox, QStackedWidget, QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QToolButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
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
ALWAYS_ON = {"pick_base", "quit", "undo", "tree_mode", "dock_mode", "log"}  # các mục dùng được khi chưa chọn folder chính
TAG_LABELS = {"text": "Chữ", "parent": "Folder cha", "date": "Ngày", "stem": "Tên gốc", "num": "Số"}
DEFAULT_TEMPLATES = {
    "folder_template": [{"tag": "text", "value": "Group"}, {"tag": "num", "width": 1}],
    "image_template": [{"tag": "parent"}, {"tag": "num", "width": 3}],
}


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


def preview_rows(pairs) -> list[tuple[str, str, bool]]:
    """Dòng (tên cũ, tên mới, bị trùng/sai) cho bảng xem trước; bỏ dòng không đổi tên."""
    bad = {str(p) for p in ops.rename_conflicts(pairs)}
    return [(old.name, new.name, str(new) in bad) for old, new in pairs if str(old) != str(new)]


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
            menu.addAction("Đổi tên…", self.win.rename_selected)
            menu.addSeparator()
            menu.addAction("Đưa vào Thùng rác", lambda: self.win.trash_folders(folders))
        else:
            images = self.selected_images()
            menu.addAction("Copy tới…", lambda: self.win.ask_transfer(images, "copy"))
            menu.addAction("Move tới…", lambda: self.win.ask_transfer(images, "move"))
            menu.addAction("Đổi tên…", self.win.rename_selected)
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
        path = Path(item.data(0, PATH_ROLE))
        return path.parent if item.data(0, KIND_ROLE) == "image" else path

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
        # Tên file dài không được ép docker rộng ra (QLabel mặc định không co nhỏ hơn chữ).
        self.lbl_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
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
        menu.addAction("Đổi tên…", self.win.rename_selected)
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
        self.base = win.base
        self.counts = {f: ops.count_images(f) for f in [win.base] + ops.all_folders(win.base)}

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
        self.resizeDocks([self.log_dock], [110], Qt.Vertical)

        self._build_menus()
        toolbar = self.addToolBar("Chính")
        toolbar.setObjectName("main_toolbar")
        toolbar.setMovable(False)
        toolbar.addAction(self.acts["pick_base"])
        self.lbl_base = QLabel("  (chưa chọn folder chính)  ")
        toolbar.addWidget(self.lbl_base)
        toolbar.addAction(self.acts["refresh"])
        toolbar.addAction(self.acts["undo"])

        QApplication.instance().focusChanged.connect(self._focus_changed)
        geometry = self.settings.get("geometry")
        if isinstance(geometry, str):
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
        last = self.settings.get("last_base")
        if isinstance(last, str) and Path(last).is_dir():
            self.set_base(Path(last))
        self._update_actions()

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
                ("rename", "Đổi tên…", "F2", self.rename_selected),
                ("trash", "Đưa vào Thùng rác", "Delete", self.delete_selected),
            ]),
            ("folder", "Folder", [
                ("new_folder", "Folder mới…", "Ctrl+Shift+N", self.new_folder),
                ("split", "Tách ra folder mới…", "Ctrl+N", self._split_active),
                ("merge", "Merge folder đã chọn", "Ctrl+M", self.merge_selected),
                None,
                ("folder_format", "Đặt format tên folder…", "", self.edit_folder_template),
                ("renumber", "Đánh số lại folder…", "", self.renumber_folders),
            ]),
            ("image", "Ảnh", [
                ("copy_to", "Copy tới…", "Ctrl+Shift+C", lambda: self.ask_transfer(self.focused_images(), "copy")),
                ("move_to", "Move tới…", "Ctrl+Shift+M", lambda: self.ask_transfer(self.focused_images(), "move")),
                None,
                ("batch_rename", "Đổi tên hàng loạt…", "", self.batch_rename_images),
            ]),
            ("cleanup", "Dọn dẹp", [
                ("clean_empty", "Xóa folder rỗng…", "", self.clean_empty_folders),
                ("flatten_single", "Gỡ folder chỉ có 1 ảnh…", "", self.flatten_single_folders),
            ]),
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
        self._update_actions()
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
        QTimer.singleShot(0, self._balance_docks)  # đợi Qt xếp layout docker mới xong rồi mới chia đều
        return dock

    def _balance_docks(self):
        """Chia đều lưới 2×2: [0] trên-trái, [1] trên-phải, [2] dưới [0], [3] dưới [1]."""
        docked = [d for d in self.docks if not d.isFloating()]
        if len(docked) != len(self.docks):
            return
        half_w, half_h = max(1, self.host.width() // 2), max(1, self.host.height() // 2)
        if len(docked) >= 2:
            self.host.resizeDocks(docked[:2], [half_w, half_w], Qt.Horizontal)
        for top, bottom in ((0, 2), (1, 3)):
            if bottom < len(docked):
                self.host.resizeDocks([docked[top], docked[bottom]], [half_h, half_h], Qt.Vertical)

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
            self._update_actions()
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

    def merge(self, folders: list[Path]):
        if len(folders) < 2:
            return
        if any(not ops.same_path(f.parent, folders[0].parent) for f in folders):
            self.say("Chỉ gộp được các folder cùng cấp.")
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
        self.delete_paths(self.focused_images())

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
