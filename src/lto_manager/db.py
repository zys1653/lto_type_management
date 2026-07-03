from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sqlite3

from .parser import ParsedNode, ParsedTape, infer_lto_type


APP_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = APP_DIR / "data" / "lto_manager.sqlite3"


@dataclass(slots=True)
class TapeRecord:
    id: int
    tape_code: str
    lto_type: str
    remaining_space_gb: float | None
    last_backup_date: str
    loss_gb: float | None
    volume_uuid: str
    generation_number: str
    index_update_time: str
    source_index_name: str
    imported_at: str
    file_count: int
    directory_count: int
    total_size_bytes: int


class Database:
    def __init__(self, path: str | Path = DEFAULT_DB_PATH) -> None:
        if str(path) == ":memory:":
            self.path = Path(":memory:")
            self.conn = sqlite3.connect(":memory:")
        else:
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def close(self) -> None:
        self.conn.close()

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS tapes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tape_code TEXT NOT NULL UNIQUE,
                lto_type TEXT NOT NULL DEFAULT '',
                remaining_space_gb REAL,
                last_backup_date TEXT NOT NULL DEFAULT '',
                loss_gb REAL,
                volume_uuid TEXT NOT NULL DEFAULT '',
                generation_number TEXT NOT NULL DEFAULT '',
                index_update_time TEXT NOT NULL DEFAULT '',
                source_index_name TEXT NOT NULL DEFAULT '',
                imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                file_count INTEGER NOT NULL DEFAULT 0,
                directory_count INTEGER NOT NULL DEFAULT 0,
                total_size_bytes INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS file_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tape_id INTEGER NOT NULL REFERENCES tapes(id) ON DELETE CASCADE,
                parent_id INTEGER REFERENCES file_nodes(id) ON DELETE CASCADE,
                path TEXT NOT NULL,
                name TEXT NOT NULL,
                node_type TEXT NOT NULL CHECK (node_type IN ('directory', 'file')),
                size_bytes INTEGER NOT NULL DEFAULT 0,
                creation_time TEXT NOT NULL DEFAULT '',
                change_time TEXT NOT NULL DEFAULT '',
                modify_time TEXT NOT NULL DEFAULT '',
                access_time TEXT NOT NULL DEFAULT '',
                backup_time TEXT NOT NULL DEFAULT '',
                fileuid TEXT NOT NULL DEFAULT '',
                readonly INTEGER NOT NULL DEFAULT 0,
                openforwrite INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_file_nodes_tape_parent
                ON file_nodes(tape_id, parent_id);
            CREATE INDEX IF NOT EXISTS idx_file_nodes_tape_path
                ON file_nodes(tape_id, path);
            """
        )
        self.backfill_last_backup_dates()
        self.conn.commit()

    def list_tapes(self) -> list[TapeRecord]:
        rows = self.conn.execute(
            """
            SELECT * FROM tapes
            ORDER BY tape_code COLLATE NOCASE
            """
        ).fetchall()
        return [_tape_record(row) for row in rows]

    def get_tape(self, tape_id: int) -> TapeRecord | None:
        row = self.conn.execute("SELECT * FROM tapes WHERE id = ?", (tape_id,)).fetchone()
        return _tape_record(row) if row else None

    def get_tape_by_code(self, tape_code: str) -> TapeRecord | None:
        row = self.conn.execute("SELECT * FROM tapes WHERE tape_code = ?", (tape_code,)).fetchone()
        return _tape_record(row) if row else None

    def create_manual_tape(self, data: dict[str, object]) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO tapes (
                tape_code, lto_type, remaining_space_gb, last_backup_date, loss_gb
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                str(data["tape_code"]).strip(),
                str(data.get("lto_type") or "").strip(),
                data.get("remaining_space_gb"),
                str(data.get("last_backup_date") or "").strip(),
                data.get("loss_gb"),
            ),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def update_tape_metadata(self, tape_id: int, data: dict[str, object]) -> None:
        self.conn.execute(
            """
            UPDATE tapes
            SET tape_code = ?,
                lto_type = ?,
                remaining_space_gb = ?,
                last_backup_date = ?,
                loss_gb = ?
            WHERE id = ?
            """,
            (
                str(data["tape_code"]).strip(),
                str(data.get("lto_type") or "").strip(),
                data.get("remaining_space_gb"),
                str(data.get("last_backup_date") or "").strip(),
                data.get("loss_gb"),
                tape_id,
            ),
        )
        self.conn.commit()

    def delete_tape(self, tape_id: int) -> None:
        self.conn.execute("DELETE FROM tapes WHERE id = ?", (tape_id,))
        self.conn.commit()

    def import_tape_index(self, parsed: ParsedTape, source_path: str | Path) -> int:
        source_name = Path(source_path).name
        root_backup_time = parsed.root.backup_time
        existing = self.get_tape_by_code(parsed.tape_code)
        with self.conn:
            if existing:
                tape_id = existing.id
                next_last_backup_date = existing.last_backup_date or root_backup_time
                self.conn.execute(
                    """
                    UPDATE tapes
                    SET volume_uuid = ?,
                        generation_number = ?,
                        index_update_time = ?,
                        last_backup_date = ?,
                        source_index_name = ?,
                        imported_at = CURRENT_TIMESTAMP,
                        file_count = ?,
                        directory_count = ?,
                        total_size_bytes = ?
                    WHERE id = ?
                    """,
                    (
                        parsed.volume_uuid,
                        parsed.generation_number,
                        parsed.update_time,
                        next_last_backup_date,
                        source_name,
                        parsed.file_count,
                        parsed.directory_count,
                        parsed.total_size_bytes,
                        tape_id,
                    ),
                )
                self.conn.execute("DELETE FROM file_nodes WHERE tape_id = ?", (tape_id,))
            else:
                cursor = self.conn.execute(
                    """
                    INSERT INTO tapes (
                        tape_code, lto_type, volume_uuid, generation_number,
                        index_update_time, last_backup_date, source_index_name,
                        file_count, directory_count, total_size_bytes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        parsed.tape_code,
                        infer_lto_type(parsed.tape_code),
                        parsed.volume_uuid,
                        parsed.generation_number,
                        parsed.update_time,
                        root_backup_time,
                        source_name,
                        parsed.file_count,
                        parsed.directory_count,
                        parsed.total_size_bytes,
                    ),
                )
                tape_id = int(cursor.lastrowid)

            self._insert_node_tree(tape_id, None, parsed.root)
        return tape_id

    def backfill_last_backup_dates(self) -> None:
        self.conn.execute(
            """
            UPDATE tapes
            SET last_backup_date = (
                SELECT backup_time
                FROM file_nodes
                WHERE file_nodes.tape_id = tapes.id
                  AND file_nodes.parent_id IS NULL
                  AND file_nodes.backup_time <> ''
                ORDER BY file_nodes.id
                LIMIT 1
            )
            WHERE last_backup_date = ''
              AND EXISTS (
                  SELECT 1
                  FROM file_nodes
                  WHERE file_nodes.tape_id = tapes.id
                    AND file_nodes.parent_id IS NULL
                    AND file_nodes.backup_time <> ''
              )
            """
        )

    def get_root_node(self, tape_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            """
            SELECT * FROM file_nodes
            WHERE tape_id = ? AND parent_id IS NULL
            ORDER BY node_type DESC, name COLLATE NOCASE
            LIMIT 1
            """,
            (tape_id,),
        ).fetchone()

    def list_children(self, tape_id: int, parent_id: int | None) -> list[sqlite3.Row]:
        if parent_id is None:
            rows = self.conn.execute(
                """
                SELECT * FROM file_nodes
                WHERE tape_id = ? AND parent_id IS NULL
                ORDER BY node_type DESC, name COLLATE NOCASE
                """,
                (tape_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT * FROM file_nodes
                WHERE tape_id = ? AND parent_id = ?
                ORDER BY node_type DESC, name COLLATE NOCASE
                """,
                (tape_id, parent_id),
            ).fetchall()
        return rows

    def _insert_node_tree(self, tape_id: int, parent_id: int | None, node: ParsedNode) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO file_nodes (
                tape_id, parent_id, path, name, node_type, size_bytes,
                creation_time, change_time, modify_time, access_time, backup_time,
                fileuid, readonly, openforwrite
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tape_id,
                parent_id,
                node.path,
                node.name,
                node.node_type,
                node.size_bytes,
                node.creation_time,
                node.change_time,
                node.modify_time,
                node.access_time,
                node.backup_time,
                node.fileuid,
                int(node.readonly),
                int(node.openforwrite),
            ),
        )
        node_id = int(cursor.lastrowid)
        for child in node.children:
            self._insert_node_tree(tape_id, node_id, child)
        return node_id


def _tape_record(row: sqlite3.Row) -> TapeRecord:
    return TapeRecord(
        id=int(row["id"]),
        tape_code=row["tape_code"],
        lto_type=row["lto_type"],
        remaining_space_gb=row["remaining_space_gb"],
        last_backup_date=row["last_backup_date"],
        loss_gb=row["loss_gb"],
        volume_uuid=row["volume_uuid"],
        generation_number=row["generation_number"],
        index_update_time=row["index_update_time"],
        source_index_name=row["source_index_name"],
        imported_at=row["imported_at"],
        file_count=int(row["file_count"]),
        directory_count=int(row["directory_count"]),
        total_size_bytes=int(row["total_size_bytes"]),
    )
