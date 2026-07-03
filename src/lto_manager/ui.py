from __future__ import annotations

from dataclasses import dataclass
import re
import sqlite3
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk
from typing import Callable

from .db import Database, TapeRecord
from .parser import LTFSParseError, parse_ltfs_schema


@dataclass(slots=True)
class DirectoryItem:
    node_id: int
    parent_id: int | None
    name: str
    depth: int
    has_children: bool
    loaded: bool = False
    expanded: bool = False


class LTOManagerApp(tk.Tk):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.title("LTO 磁带离线管理")
        self.geometry("1180x680")
        self.minsize(980, 560)

        self.tape_tree: ttk.Treeview
        self.sort_column = "tape_code"
        self.sort_descending = False
        self.heading_labels: dict[str, str] = {}
        self._build_overview()
        self.refresh_tapes()

    def _build_overview(self) -> None:
        container = ttk.Frame(self, padding=10)
        container.pack(fill=tk.BOTH, expand=True)

        toolbar = ttk.Frame(container)
        toolbar.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(toolbar, text="添加磁带(导入索引)", command=self.import_index).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="新增手动记录", command=self.create_manual_tape).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="编辑", command=self.edit_selected_tape).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="详细信息", command=self.open_selected_details).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="删除", command=self.delete_selected_tape).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="刷新", command=self.refresh_tapes).pack(side=tk.LEFT)

        columns = (
            "tape_code",
            "lto_type",
            "remaining_space_gb",
            "last_backup_date",
            "loss_gb",
            "index_update_time",
            "file_count",
            "total_size",
        )
        self.tape_tree = ttk.Treeview(container, columns=columns, show="headings", selectmode="browse")
        self.heading_labels = {
            "tape_code": "磁带编号",
            "lto_type": "磁带类型",
            "remaining_space_gb": "剩余空间(GB)",
            "last_backup_date": "上次备份日期",
            "loss_gb": "LOSS(GB)",
            "index_update_time": "索引更新时间",
            "file_count": "文件数",
            "total_size": "总文件大小",
        }
        widths = {
            "tape_code": 120,
            "lto_type": 90,
            "remaining_space_gb": 120,
            "last_backup_date": 190,
            "loss_gb": 100,
            "index_update_time": 210,
            "file_count": 90,
            "total_size": 120,
        }
        for column in columns:
            self.tape_tree.heading(column, command=lambda col=column: self.sort_by_column(col))
            self.tape_tree.column(column, width=widths[column], anchor=tk.W)
        self._update_sort_headings()

        yscroll = ttk.Scrollbar(container, orient=tk.VERTICAL, command=self.tape_tree.yview)
        self.tape_tree.configure(yscrollcommand=yscroll.set)
        self.tape_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tape_tree.bind("<Double-1>", lambda _event: self.open_selected_details())

    def sort_by_column(self, column: str) -> None:
        if self.sort_column == column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = column
            self.sort_descending = False
        self.refresh_tapes()

    def refresh_tapes(self) -> None:
        selected_id = self._selected_tape_id()
        self.tape_tree.delete(*self.tape_tree.get_children())
        for tape in sorted(self.db.list_tapes(), key=self._sort_key, reverse=self.sort_descending):
            self.tape_tree.insert(
                "",
                tk.END,
                iid=str(tape.id),
                values=(
                    tape.tape_code,
                    tape.lto_type,
                    _format_float(tape.remaining_space_gb),
                    tape.last_backup_date,
                    _format_float(tape.loss_gb),
                    tape.index_update_time,
                    tape.file_count,
                    format_size(tape.total_size_bytes),
                ),
            )
        self._update_sort_headings()
        if selected_id and self.tape_tree.exists(str(selected_id)):
            self.tape_tree.selection_set(str(selected_id))

    def _sort_key(self, tape: TapeRecord) -> tuple[int, object]:
        column = self.sort_column
        if column == "remaining_space_gb":
            value = tape.remaining_space_gb
            return (1, 0.0) if value is None else (0, float(value))
        if column == "loss_gb":
            value = tape.loss_gb
            return (1, 0.0) if value is None else (0, float(value))
        if column == "file_count":
            return (0, tape.file_count)
        if column == "total_size":
            return (0, tape.total_size_bytes)
        value = getattr(tape, column, "") or ""
        return (1, "") if value == "" else (0, str(value).casefold())

    def _update_sort_headings(self) -> None:
        for column, label in self.heading_labels.items():
            suffix = ""
            if column == self.sort_column:
                suffix = " ↓" if self.sort_descending else " ↑"
            self.tape_tree.heading(column, text=f"{label}{suffix}")

    def import_index(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 LTFSCopyGUI/LTFS 索引文件",
            filetypes=[("LTFS schema", "*.schema *.xml"), ("All files", "*.*")],
        )
        if not path:
            return

        try:
            parsed = parse_ltfs_schema(path)
        except LTFSParseError as exc:
            messagebox.showerror("导入失败", str(exc))
            return

        existing = self.db.get_tape_by_code(parsed.tape_code)
        if existing:
            ok = messagebox.askyesno(
                "覆盖已有索引",
                f"磁带 {parsed.tape_code} 已存在。\n\n"
                "是否覆盖它的文件结构和索引元数据？\n"
                "磁带类型、剩余空间、手动填写的上次备份日期和 LOSS 会保留。",
            )
            if not ok:
                return

        try:
            tape_id = self.db.import_tape_index(parsed, path)
        except sqlite3.Error as exc:
            messagebox.showerror("保存失败", f"数据库写入失败：{exc}")
            return

        self.refresh_tapes()
        self.tape_tree.selection_set(str(tape_id))
        messagebox.showinfo(
            "导入完成",
            f"已导入 {parsed.tape_code}\n"
            f"文件数：{parsed.file_count}\n"
            f"总大小：{format_size(parsed.total_size_bytes)}\n"
            f"上次备份时间：{parsed.root.backup_time or '-'}",
        )

    def create_manual_tape(self) -> None:
        dialog = TapeEditDialog(self, "新增手动记录")
        if not dialog.result:
            return
        try:
            tape_id = self.db.create_manual_tape(dialog.result)
        except sqlite3.IntegrityError:
            messagebox.showerror("保存失败", "磁带编号已存在。")
            return
        self.refresh_tapes()
        self.tape_tree.selection_set(str(tape_id))

    def edit_selected_tape(self) -> None:
        tape = self._selected_tape()
        if not tape:
            messagebox.showwarning("未选择", "请先选择一个磁带记录。")
            return
        dialog = TapeEditDialog(self, "编辑磁带记录", tape)
        if not dialog.result:
            return
        try:
            self.db.update_tape_metadata(tape.id, dialog.result)
        except sqlite3.IntegrityError:
            messagebox.showerror("保存失败", "磁带编号已存在。")
            return
        self.refresh_tapes()
        self.tape_tree.selection_set(str(tape.id))

    def delete_selected_tape(self) -> None:
        tape = self._selected_tape()
        if not tape:
            messagebox.showwarning("未选择", "请先选择一个磁带记录。")
            return
        ok = messagebox.askyesno("确认删除", f"确定删除磁带 {tape.tape_code} 及其离线文件索引吗？")
        if ok:
            self.db.delete_tape(tape.id)
            self.refresh_tapes()

    def open_selected_details(self) -> None:
        tape = self._selected_tape()
        if not tape:
            messagebox.showwarning("未选择", "请先选择一个磁带记录。")
            return
        TapeDetailWindow(self, self.db, tape)

    def _selected_tape_id(self) -> int | None:
        selected = self.tape_tree.selection()
        return int(selected[0]) if selected else None

    def _selected_tape(self) -> TapeRecord | None:
        tape_id = self._selected_tape_id()
        return self.db.get_tape(tape_id) if tape_id is not None else None


class TapeEditDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, title: str, tape: TapeRecord | None = None) -> None:
        super().__init__(parent)
        self.result: dict[str, object] | None = None
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        self.vars = {
            "tape_code": tk.StringVar(value=tape.tape_code if tape else ""),
            "lto_type": tk.StringVar(value=tape.lto_type if tape else ""),
            "remaining_space_gb": tk.StringVar(value=_format_float(tape.remaining_space_gb) if tape else ""),
            "last_backup_date": tk.StringVar(value=tape.last_backup_date if tape else ""),
            "loss_gb": tk.StringVar(value=_format_float(tape.loss_gb) if tape else ""),
        }
        labels = {
            "tape_code": "磁带编号",
            "lto_type": "磁带类型",
            "remaining_space_gb": "剩余空间(GB)",
            "last_backup_date": "上次备份日期",
            "loss_gb": "LOSS(GB/MB/TB)",
        }
        for row, key in enumerate(self.vars):
            ttk.Label(frame, text=labels[key]).grid(row=row, column=0, sticky=tk.W, pady=4)
            ttk.Entry(frame, textvariable=self.vars[key], width=36).grid(row=row, column=1, sticky=tk.EW, pady=4)

        button_row = ttk.Frame(frame)
        button_row.grid(row=len(self.vars), column=0, columnspan=2, sticky=tk.E, pady=(10, 0))
        ttk.Button(button_row, text="取消", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(button_row, text="保存", command=self._save).pack(side=tk.RIGHT)

        self.bind("<Return>", lambda _event: self._save())
        self.bind("<Escape>", lambda _event: self.destroy())
        self.wait_window(self)

    def _save(self) -> None:
        tape_code = self.vars["tape_code"].get().strip()
        if not tape_code:
            messagebox.showerror("输入错误", "磁带编号不能为空。", parent=self)
            return
        try:
            remaining = parse_optional_float(self.vars["remaining_space_gb"].get(), "剩余空间")
            loss = parse_loss_gb(self.vars["loss_gb"].get())
        except ValueError as exc:
            messagebox.showerror("输入错误", str(exc), parent=self)
            return

        self.result = {
            "tape_code": tape_code,
            "lto_type": self.vars["lto_type"].get().strip(),
            "remaining_space_gb": remaining,
            "last_backup_date": self.vars["last_backup_date"].get().strip(),
            "loss_gb": loss,
        }
        self.destroy()


class DirectoryTree(ttk.Frame):
    row_height = 22
    indent = 18
    margin_x = 8
    toggle_size = 9

    def __init__(self, parent: tk.Widget, db: Database, tape_id: int, on_select: Callable[[int], None]) -> None:
        super().__init__(parent)
        self.db = db
        self.tape_id = tape_id
        self.on_select = on_select
        self.items: dict[int, DirectoryItem] = {}
        self.visible_ids: list[int] = []
        self.selected_id: int | None = None
        self.text_font = font.nametofont("TkDefaultFont")

        self.canvas = tk.Canvas(self, background="white", highlightthickness=1, highlightbackground="#9aa7b3")
        self.vscroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.hscroll = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vscroll.set, xscrollcommand=self.hscroll.set)

        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vscroll.grid(row=0, column=1, sticky="ns")
        self.hscroll.grid(row=1, column=0, sticky="ew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Configure>", lambda _event: self._render())

    def load(self) -> None:
        root = self.db.get_root_node(self.tape_id)
        if root is None:
            self._render_empty()
            return
        item = DirectoryItem(
            node_id=int(root["id"]),
            parent_id=None,
            name=root["name"],
            depth=0,
            has_children=self._has_directory_child(int(root["id"])),
            expanded=True,
        )
        self.items[item.node_id] = item
        self.selected_id = item.node_id
        self._ensure_loaded(item.node_id)
        self._rebuild_visible()
        self._render()
        self.on_select(item.node_id)

    def _render_empty(self) -> None:
        self.canvas.delete("all")
        self.canvas.create_text(10, 10, anchor=tk.NW, text="当前磁带还没有导入索引。", fill="#555")
        self.canvas.configure(scrollregion=(0, 0, 360, 80))

    def _rebuild_visible(self) -> None:
        roots = [item.node_id for item in self.items.values() if item.parent_id is None]
        self.visible_ids = []
        for node_id in sorted(roots):
            self._append_visible(node_id)

    def _append_visible(self, node_id: int) -> None:
        self.visible_ids.append(node_id)
        item = self.items[node_id]
        if item.expanded:
            children = [child.node_id for child in self.items.values() if child.parent_id == node_id]
            children.sort(key=lambda child_id: self.items[child_id].name.casefold())
            for child_id in children:
                self._append_visible(child_id)

    def _render(self) -> None:
        self.canvas.delete("all")
        max_width = self.canvas.winfo_width()
        for index, node_id in enumerate(self.visible_ids):
            item = self.items[node_id]
            y_top = index * self.row_height
            y_mid = y_top + self.row_height // 2
            x_toggle = self.margin_x + item.depth * self.indent
            x_text = x_toggle + 16

            if item.node_id == self.selected_id:
                self.canvas.create_rectangle(
                    0,
                    y_top,
                    max(self.canvas.winfo_width(), x_text + self.text_font.measure(item.name) + 20),
                    y_top + self.row_height,
                    fill="#0a64d8",
                    outline="",
                )
                text_fill = "white"
            else:
                text_fill = "black"

            self._draw_connectors(item, x_toggle, y_mid)
            if item.has_children:
                self._draw_toggle(x_toggle, y_mid, item.expanded)
            else:
                self.canvas.create_rectangle(x_toggle + 3, y_mid - 3, x_toggle + 9, y_mid + 3, outline="#b5b5b5")

            text_id = self.canvas.create_text(x_text, y_mid, anchor=tk.W, text=item.name, fill=text_fill, font=self.text_font)
            bbox = self.canvas.bbox(text_id)
            if bbox:
                max_width = max(max_width, bbox[2] + 40)

        total_height = max(len(self.visible_ids) * self.row_height, self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, max_width, total_height))

    def _draw_connectors(self, item: DirectoryItem, x_toggle: int, y_mid: int) -> None:
        line_color = "#8c8c8c"
        dash = (1, 2)
        if item.parent_id is not None:
            parent_x = self.margin_x + (item.depth - 1) * self.indent + self.toggle_size
            self.canvas.create_line(parent_x, y_mid, x_toggle, y_mid, fill=line_color, dash=dash)
        current_parent = item.parent_id
        depth = item.depth - 1
        while current_parent is not None and depth >= 0:
            parent = self.items[current_parent]
            if self._has_next_sibling(parent.node_id):
                x = self.margin_x + depth * self.indent + self.toggle_size
                y_top = self.visible_ids.index(item.node_id) * self.row_height
                self.canvas.create_line(x, y_top, x, y_top + self.row_height, fill=line_color, dash=dash)
            current_parent = parent.parent_id
            depth -= 1

    def _draw_toggle(self, x: int, y: int, expanded: bool) -> None:
        size = self.toggle_size
        self.canvas.create_rectangle(x, y - size // 2, x + size, y + size // 2, fill="white", outline="#808080")
        self.canvas.create_line(x + 2, y, x + size - 2, y, fill="#404040")
        if not expanded:
            self.canvas.create_line(x + size // 2, y - size // 2 + 2, x + size // 2, y + size // 2 - 2, fill="#404040")

    def _on_click(self, event: tk.Event) -> None:
        node_id = self._node_at_event(event)
        if node_id is None:
            return
        item = self.items[node_id]
        x = self.canvas.canvasx(event.x)
        toggle_left = self.margin_x + item.depth * self.indent
        if item.has_children and toggle_left - 3 <= x <= toggle_left + 16:
            self._toggle(node_id)
        else:
            self._select(node_id)

    def _on_double_click(self, event: tk.Event) -> None:
        node_id = self._node_at_event(event)
        if node_id is not None and self.items[node_id].has_children:
            self._toggle(node_id)

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _node_at_event(self, event: tk.Event) -> int | None:
        y = self.canvas.canvasy(event.y)
        index = int(y // self.row_height)
        if 0 <= index < len(self.visible_ids):
            return self.visible_ids[index]
        return None

    def _select(self, node_id: int) -> None:
        self.selected_id = node_id
        self._render()
        self.on_select(node_id)

    def _toggle(self, node_id: int) -> None:
        item = self.items[node_id]
        self._ensure_loaded(node_id)
        item.expanded = not item.expanded
        self.selected_id = node_id
        self._rebuild_visible()
        self._render()
        self.on_select(node_id)

    def _ensure_loaded(self, node_id: int) -> None:
        item = self.items[node_id]
        if item.loaded:
            return
        for child in self.db.list_children(self.tape_id, node_id):
            if child["node_type"] != "directory":
                continue
            child_id = int(child["id"])
            self.items[child_id] = DirectoryItem(
                node_id=child_id,
                parent_id=node_id,
                name=child["name"],
                depth=item.depth + 1,
                has_children=self._has_directory_child(child_id),
            )
        item.loaded = True

    def _has_directory_child(self, node_id: int) -> bool:
        for child in self.db.list_children(self.tape_id, node_id):
            if child["node_type"] == "directory":
                return True
        return False

    def _has_next_sibling(self, node_id: int) -> bool:
        item = self.items[node_id]
        if item.parent_id is None:
            return False
        siblings = [child for child in self.items.values() if child.parent_id == item.parent_id]
        siblings.sort(key=lambda child: child.name.casefold())
        for index, sibling in enumerate(siblings):
            if sibling.node_id == node_id:
                return index < len(siblings) - 1
        return False


class TapeDetailWindow(tk.Toplevel):
    def __init__(self, parent: tk.Tk, db: Database, tape: TapeRecord) -> None:
        super().__init__(parent)
        self.db = db
        self.tape = tape
        self.title(f"{tape.tape_code} - 详细信息")
        self.geometry("1280x720")
        self.minsize(980, 560)

        header = ttk.Frame(self, padding=(10, 8))
        header.pack(fill=tk.X)
        ttk.Label(
            header,
            text=(
                f"{tape.tape_code}    {tape.lto_type or '-'}    "
                f"索引更新时间: {tape.index_update_time or '-'}    "
                f"上次备份: {tape.last_backup_date or '-'}    "
                f"文件数: {tape.file_count}    总大小: {format_size(tape.total_size_bytes)}"
            ),
        ).pack(side=tk.LEFT)

        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=3)
        paned.add(right, weight=4)

        self.dir_tree = DirectoryTree(left, self.db, self.tape.id, self._show_children)
        self.dir_tree.pack(fill=tk.BOTH, expand=True)

        columns = ("name", "size", "created", "backup", "modified", "fileuid", "readonly", "openforwrite")
        self.file_tree = ttk.Treeview(right, columns=columns, show="headings", selectmode="browse")
        headings = {
            "name": "名称",
            "size": "大小",
            "created": "创建时间",
            "backup": "备份时间",
            "modified": "修改时间",
            "fileuid": "文件序号",
            "readonly": "只读",
            "openforwrite": "文件已打开",
        }
        widths = {
            "name": 320,
            "size": 95,
            "created": 190,
            "backup": 190,
            "modified": 190,
            "fileuid": 90,
            "readonly": 70,
            "openforwrite": 90,
        }
        for column in columns:
            self.file_tree.heading(column, text=headings[column])
            self.file_tree.column(column, width=widths[column], anchor=tk.W)
        self.file_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        file_scroll = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self.file_tree.yview)
        self.file_tree.configure(yscrollcommand=file_scroll.set)
        file_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.dir_tree.load()

    def _show_children(self, node_id: int) -> None:
        self.file_tree.delete(*self.file_tree.get_children())
        for child in self.db.list_children(self.tape.id, node_id):
            self.file_tree.insert(
                "",
                tk.END,
                values=(
                    child["name"],
                    "<DIR>" if child["node_type"] == "directory" else format_size(child["size_bytes"]),
                    child["creation_time"],
                    child["backup_time"],
                    child["modify_time"],
                    child["fileuid"],
                    bool_text(child["readonly"]),
                    bool_text(child["openforwrite"]),
                ),
            )


def format_size(size_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size_bytes} B"


def bool_text(value: object) -> str:
    return "True" if bool(value) else "False"


def parse_optional_float(value: str, field_name: str = "数值") -> float | None:
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f"{field_name}格式错误：{text}") from exc


def parse_loss_gb(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*([a-zA-Z]*)", text)
    if not match:
        raise ValueError(f"LOSS 格式错误：{text}")
    number = float(match.group(1))
    unit = match.group(2).lower() or "gb"
    factors = {
        "b": 1 / (1024**3),
        "byte": 1 / (1024**3),
        "bytes": 1 / (1024**3),
        "kb": 1 / (1024**2),
        "k": 1 / (1024**2),
        "mb": 1 / 1024,
        "m": 1 / 1024,
        "gb": 1,
        "g": 1,
        "tb": 1024,
        "t": 1024,
    }
    if unit not in factors:
        raise ValueError(f"LOSS 单位不支持：{unit}。请使用 KB、MB、GB 或 TB。")
    return number * factors[unit]


def _format_float(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}"
