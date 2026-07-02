from pathlib import Path
import unittest

from src.lto_manager.parser import infer_lto_type, parse_ltfs_schema


SAMPLE = Path(r"C:\Users\ROG\Desktop\LTFSIndex_Autosave_HLJ113L5_GEN38_Pa_B5_20260702_123100.8758835.schema")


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
        self.assertGreater(parsed.file_count, 0)
        self.assertGreater(parsed.directory_count, 0)
        self.assertGreater(parsed.total_size_bytes, 0)
        self.assertEqual(parsed.root.node_type, "directory")


if __name__ == "__main__":
    unittest.main()
