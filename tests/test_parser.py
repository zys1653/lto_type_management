from pathlib import Path
import unittest

from src.lto_manager.db import Database
from src.lto_manager.parser import ParsedNode, ParsedTape, infer_lto_type, parse_ltfs_schema
from src.lto_manager.ui import parse_loss_gb


SAMPLE = Path(r"C:\Users\ROG\Desktop\LTFSIndex_Autosave_HLJ113L5_GEN38_Pa_B5_20260702_123100.8758835.schema")
ROOT_BACKUP_TIME = "2025-04-05T01:53:42.859453000Z"


class ParserTests(unittest.TestCase):
    def test_infer_lto_type_from_code_suffix(self) -> None:
        self.assertEqual(infer_lto_type("HLJ113L5"), "LTO5")
        self.assertEqual(infer_lto_type("ABC999L6"), "LTO6")
        self.assertEqual(infer_lto_type("NO_SUFFIX"), "")

    @unittest.skipUnless(SAMPLE.exists(), "sample schema is not available on this machine")
    def test_parse_sample_schema_metadata_and_tree(self) -> None:
        parsed = parse_ltfs_schema(SAMPLE)

        self.assertEqual(parsed.tape_code, "HLJ113L5")
        self.assertEqual(parsed.generation_number, "38")
        self.assertEqual(parsed.volume_uuid, "c0b0010f-ff22-4446-b118-44bad866ca3e")
        self.assertEqual(parsed.update_time, "2025-03-22T02:57:52.920881400Z")
        self.assertTrue(parsed.root.backup_time)
        self.assertGreater(parsed.file_count, 0)
        self.assertGreater(parsed.directory_count, 0)
        self.assertGreater(parsed.total_size_bytes, 0)
        self.assertEqual(parsed.root.node_type, "directory")


class LossParsingTests(unittest.TestCase):
    def test_parse_loss_accepts_plain_gb_and_units(self) -> None:
        self.assertIsNone(parse_loss_gb(""))
        self.assertEqual(parse_loss_gb("123"), 123)
        self.assertEqual(parse_loss_gb("123GB"), 123)
        self.assertAlmostEqual(parse_loss_gb("500MB"), 500 / 1024)
        self.assertEqual(parse_loss_gb("1.5TB"), 1536)
        self.assertAlmostEqual(parse_loss_gb("1024 KB"), 1 / 1024)

    def test_parse_loss_rejects_invalid_unit(self) -> None:
        with self.assertRaises(ValueError):
            parse_loss_gb("12XB")
        with self.assertRaises(ValueError):
            parse_loss_gb("abc")


class DatabaseImportTests(unittest.TestCase):
    def test_new_import_uses_root_backup_time_as_last_backup_date(self) -> None:
        db = Database(":memory:")
        try:
            tape_id = db.import_tape_index(_parsed_tape("000271L5"), "sample.schema")
            tape = db.get_tape(tape_id)
            self.assertIsNotNone(tape)
            self.assertEqual(tape.last_backup_date, ROOT_BACKUP_TIME)
        finally:
            db.close()

    def test_existing_empty_last_backup_date_is_filled_on_reimport(self) -> None:
        db = Database(":memory:")
        try:
            tape_id = db.create_manual_tape(
                {
                    "tape_code": "000271L5",
                    "lto_type": "LTO5",
                    "remaining_space_gb": None,
                    "last_backup_date": "",
                    "loss_gb": None,
                }
            )
            db.import_tape_index(_parsed_tape("000271L5"), "sample.schema")
            tape = db.get_tape(tape_id)
            self.assertIsNotNone(tape)
            self.assertEqual(tape.last_backup_date, ROOT_BACKUP_TIME)
        finally:
            db.close()

    def test_existing_manual_last_backup_date_is_preserved_on_reimport(self) -> None:
        db = Database(":memory:")
        try:
            tape_id = db.create_manual_tape(
                {
                    "tape_code": "000271L5",
                    "lto_type": "LTO5",
                    "remaining_space_gb": None,
                    "last_backup_date": "manual-date",
                    "loss_gb": None,
                }
            )
            db.import_tape_index(_parsed_tape("000271L5"), "sample.schema")
            tape = db.get_tape(tape_id)
            self.assertIsNotNone(tape)
            self.assertEqual(tape.last_backup_date, "manual-date")
        finally:
            db.close()


def _parsed_tape(tape_code: str) -> ParsedTape:
    root = ParsedNode(
        name=tape_code,
        node_type="directory",
        path=tape_code,
        backup_time=ROOT_BACKUP_TIME,
        fileuid="1",
        children=[
            ParsedNode(
                name="file.bin",
                node_type="file",
                path=f"{tape_code}/file.bin",
                size_bytes=1024,
                backup_time=ROOT_BACKUP_TIME,
                fileuid="2",
            )
        ],
    )
    return ParsedTape(
        tape_code=tape_code,
        volume_uuid="uuid",
        generation_number="1",
        update_time="2025-04-05T06:42:02.397653900Z",
        creator="test",
        root=root,
        file_count=1,
        directory_count=1,
        total_size_bytes=1024,
    )


if __name__ == "__main__":
    unittest.main()
