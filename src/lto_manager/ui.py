from __future__ import annotations

from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .db import Database, TapeRecord
from .parser import LTFSParseError, parse_ltfs_schema


class LTOManagerApp(tk.Tk):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.title("LTO 磁带离线管理")
        self.geometry("1180x680")
        self.minsize(980, 560)

        self.tape_tree: ttk.Treeview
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
        headings = {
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
            "remaining_space_gb": 110,
            "last_backup_date": 120,
            "loss_gb": 90,
            "index_update_time": 210,
            "file_count": 90,
            "total_size": 120,
        }
        for column in columns:
            self.tape_tree.heading(column, text=headings[column])
            self.tape_tree.column(column, width=widths[column], anchor=tk.W)

        yscroll = ttk.Scrollbar(container, orient=tk.VERTICAL, command=self.tape_tree.yview)
        self.tape_tree.configure(yscrollcommand=yscroll.set)
        self.tape_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tape_tree.bind("<Double-1>", lambda _event: self.open_selected_details())

    def refresh_tapes(self) -> None:
        selected_id = self._selected_tape_id()
        self.tape_tree.delete(*self.tape_tree.get_children())
        for tape in self.db.list_tapes():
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
        if selected_id and self.tape_tree.exists(str(selected_id)):
            self.tape_tree.selection_set(str(selected_id))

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
                "磁带类型、剩余空间、上次备份日期和 LOSS 会保留。",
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
            f"总大小：{format_size(parsed.total_size_bytes)}",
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
            "loss_gb": "LOSS(GB)",
        }
        for row, key in enumerate(self.vars):
            ttk.Label(frame, text=labels[key]).grid(row=row, column=0, sticky=tk.W, pady=4)
            ttk.Entry(frame, textvariable=self.vars[key], width=34).grid(row=row, column=1, sticky=tk.EW, pady=4)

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
            remaining = _parse_optional_float(self.vars["remaining_space_gb"].get())
            loss = _parse_optional_float(self.vars["loss_gb"].get())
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


class TapeDetailWindow(tk.Toplevel):
    def __init__(self, parent: tk.Tk, db: Database, tape: TapeRecord) -> None:
        super().__init__(parent)
        self.db = db
        self.tape = tape
        self.title(f"{tape.tape_code} - 详细信息")
        self.geometry("1220x700")
        self.minsize(900, 520)
        self.loaded_dirs: set[int] = set()

        header = ttk.Frame(self, padding=(10, 8))
        header.pack(fill=tk.X)
        ttk.Label(
            header,
            text=(
                f"{tape.tape_code}    {tape.lto_type or '-'}    "
                f"索引更新时间: {tape.index_update_time or '-'}    "
                f"文件数: {tape.file_count}    总大小: {format_size(tape.total_size_bytes)}"
            ),
        ).pack(side=tk.LEFT)

        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=1)
        paned.add(right, weight=2)

        self.dir_tree = ttk.Treeview(left, columns=("path",), show="tree", selectmode="browse")
        self.dir_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        dir_scroll = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.dir_tree.yview)
        self.dir_tree.configure(yscrollcommand=dir_scroll.set)
        dir_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        columns = ("name", "size", "created", "modified", "fileuid", "readonly", "openforwrite")
        self.file_tree = ttk.Treeview(right, columns=columns, show="headings", selectmode="browse")
        headings = {
            "name": "名称",
            "size": "大小",
            "created": "创建时间",
            "modified": "修改时间",
            "fileuid": "文件序号",
            "readonly": "只读",
            "openforwrite": "文件已打开",
        }
        widths = {
            "name": 320,
            "size": 95,
            "created": 190,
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

        self.dir_tree.bind("<<TreeviewOpen>>", self._on_dir_open)
        self.dir_tree.bind("<<TreeviewSelect>>", self._on_dir_select)

        self._load_root()

    def _load_root(self) -> None:
        root = self.db.get_root_node(self.tape.id)
        if root is None:
            self.file_tree.insert("", tk.END, values=("当前磁带还没有导入索引。", "", "", "", "", "", ""))
            return
        item_id = str(root["id"])
        self.dir_tree.insert("", tk.END, iid=item_id, text=root["name"], open=True)
        self._populate_directory(root["id"])
        self.dir_tree.selection_set(item_id)
        self._show_children(root["id"])

    def _populate_directory(self, node_id: int) -> None:
        if node_id in self.loaded_dirs:
            return
        for child in self.db.list_children(self.tape.id, node_id):
            if child["node_type"] == "directory":
                child_id = str(child["id"])
                self.dir_tree.insert(str(node_id), tk.END, iid=child_id, text=child["name"])
                if self._has_directory_child(child["id"]):
                    self.dir_tree.insert(child_id, tk.END, iid=f"dummy-{child_id}", text="...")
        self.loaded_dirs.add(node_id)

    def _has_directory_child(self, node_id: int) -> bool:
        for child in self.db.list_children(self.tape.id, node_id):
            if child["node_type"] == "directory":
                return True
        return False

    def _on_dir_open(self, _event: tk.Event) -> None:
        selected = self.dir_tree.focus()
        if selected.startswith("dummy-"):
            return
        for child in self.dir_tree.get_children(selected):
            if child.startswith("dummy-"):
                self.dir_tree.delete(child)
        self._populate_directory(int(selected))

    def _on_dir_select(self, _event: tk.Event) -> None:
        selected = self.dir_tree.selection()
        if selected and not selected[0].startswith("dummy-"):
            self._show_children(int(selected[0]))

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


def _format_float(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}"


def _parse_optional_float(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f"数值字段格式错误：{text}") from exc
