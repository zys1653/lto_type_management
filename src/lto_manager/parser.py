from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import xml.etree.ElementTree as ET


@dataclass(slots=True)
class ParsedNode:
    name: str
    node_type: str
    path: str
    size_bytes: int = 0
    creation_time: str = ""
    change_time: str = ""
    modify_time: str = ""
    access_time: str = ""
    backup_time: str = ""
    fileuid: str = ""
    readonly: bool = False
    openforwrite: bool = False
    children: list["ParsedNode"] = field(default_factory=list)


@dataclass(slots=True)
class ParsedTape:
    tape_code: str
    volume_uuid: str
    generation_number: str
    update_time: str
    creator: str
    root: ParsedNode
    file_count: int
    directory_count: int
    total_size_bytes: int


class LTFSParseError(ValueError):
    """Raised when an LTFS schema file cannot be parsed as a supported index."""


def parse_ltfs_schema(path: str | Path) -> ParsedTape:
    schema_path = Path(path)
    try:
        tree = ET.parse(schema_path)
    except ET.ParseError as exc:
        raise LTFSParseError(f"XML parse failed: {exc}") from exc
    except OSError as exc:
        raise LTFSParseError(f"Cannot read schema file: {exc}") from exc

    root = tree.getroot()
    if _strip_ns(root.tag) != "ltfsindex":
        raise LTFSParseError("Root element is not <ltfsindex>.")

    root_dir = _first_child(root, "directory")
    if root_dir is None:
        raise LTFSParseError("No root <directory> found in LTFS index.")

    parsed_root = _parse_directory(root_dir, "")
    stats = _collect_stats(parsed_root)

    return ParsedTape(
        tape_code=parsed_root.name,
        volume_uuid=_text(root, "volumeuuid"),
        generation_number=_text(root, "generationnumber"),
        update_time=_text(root, "updatetime"),
        creator=_text(root, "creator"),
        root=parsed_root,
        file_count=stats["files"],
        directory_count=stats["directories"],
        total_size_bytes=stats["size"],
    )


def infer_lto_type(tape_code: str) -> str:
    match = re.search(r"L(\d+)$", tape_code.strip(), flags=re.IGNORECASE)
    if not match:
        return ""
    return f"LTO{match.group(1)}"


def _parse_directory(element: ET.Element, parent_path: str) -> ParsedNode:
    name = _text(element, "name") or "(unnamed)"
    path = _join_path(parent_path, name)
    node = ParsedNode(
        name=name,
        node_type="directory",
        path=path,
        creation_time=_text(element, "creationtime"),
        change_time=_text(element, "changetime"),
        modify_time=_text(element, "modifytime"),
        access_time=_text(element, "accesstime"),
        backup_time=_text(element, "backuptime"),
        fileuid=_text(element, "fileuid"),
        readonly=_bool_text(element, "readonly"),
    )

    contents = _first_child(element, "contents")
    if contents is not None:
        for child in contents:
            tag = _strip_ns(child.tag)
            if tag == "directory":
                node.children.append(_parse_directory(child, path))
            elif tag == "file":
                node.children.append(_parse_file(child, path))
    return node


def _parse_file(element: ET.Element, parent_path: str) -> ParsedNode:
    name = _text(element, "name") or "(unnamed)"
    size_text = _text(element, "length")
    try:
        size_bytes = int(size_text) if size_text else 0
    except ValueError:
        size_bytes = 0

    return ParsedNode(
        name=name,
        node_type="file",
        path=_join_path(parent_path, name),
        size_bytes=size_bytes,
        creation_time=_text(element, "creationtime"),
        change_time=_text(element, "changetime"),
        modify_time=_text(element, "modifytime"),
        access_time=_text(element, "accesstime"),
        backup_time=_text(element, "backuptime"),
        fileuid=_text(element, "fileuid"),
        readonly=_bool_text(element, "readonly"),
        openforwrite=_bool_text(element, "openforwrite"),
    )


def _collect_stats(node: ParsedNode) -> dict[str, int]:
    files = 0
    directories = 1 if node.node_type == "directory" else 0
    size = node.size_bytes if node.node_type == "file" else 0
    for child in node.children:
        child_stats = _collect_stats(child)
        files += child_stats["files"]
        directories += child_stats["directories"]
        size += child_stats["size"]
    if node.node_type == "file":
        files += 1
    return {"files": files, "directories": directories, "size": size}


def _text(parent: ET.Element, tag: str) -> str:
    child = _first_child(parent, tag)
    return (child.text or "").strip() if child is not None else ""


def _bool_text(parent: ET.Element, tag: str) -> bool:
    return _text(parent, tag).lower() == "true"


def _first_child(parent: ET.Element, tag: str) -> ET.Element | None:
    for child in parent:
        if _strip_ns(child.tag) == tag:
            return child
    return None


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _join_path(parent_path: str, name: str) -> str:
    return f"{parent_path}/{name}" if parent_path else name
