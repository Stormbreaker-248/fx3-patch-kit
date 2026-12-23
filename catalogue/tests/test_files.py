# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Writing and reading the catalogue's files: what catalib writes, it reads back the same, and it writes it the same way every
time (LF only, a final newline, keys in the order given).

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, K, CATALOGUE, read  # noqa: E402

SAMPLE = {"zebra": 1, "apple": {"n": [1, 2, {"deep": True}], "none": None}, "text": "café → \"quoted\" \\ back",
          "lines": "one\ntwo\ttab", "empty": {}, "list": []}


class Json(unittest.TestCase):
    def test_dumps_is_one_space_indented_lf_only_with_a_final_newline(self):
        text = C.dumps(SAMPLE)
        self.assertTrue(text.startswith('{\n "zebra": 1,\n "apple": {\n  "n": [\n   1,'), text)
        self.assertTrue(text.endswith("}\n") and not text.endswith("\n\n"))
        self.assertNotIn("\r", text)
        self.assertFalse(any(line != line.rstrip() for line in text.split("\n")), "trailing spaces")

    def test_dumps_keeps_the_order_of_keys_and_text_as_it_is(self):
        text = C.dumps(SAMPLE)
        self.assertEqual(list(json.loads(text)), list(SAMPLE))
        self.assertIn("café →", text)                              # not turned into \u escapes
        self.assertLess(text.index('"zebra"'), text.index('"apple"'))    # not sorted

    def test_dumps_then_loads_gives_the_same_and_dumps_again_the_same_text(self):
        text = C.dumps(SAMPLE)
        self.assertEqual(json.loads(text), SAMPLE)
        self.assertEqual(C.dumps(json.loads(text)), text)

    def test_write_text_then_load_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "deeper" / "still" / "file.json"                # folders are made as needed
            self.assertTrue(C.write_text(path, C.dumps(SAMPLE)))
            back = C.load_json(path)
            self.assertEqual(back, SAMPLE)
            self.assertEqual(list(back), list(SAMPLE))
            self.assertEqual(list(back["apple"]), list(SAMPLE["apple"]))
            self.assertEqual(path.read_bytes(), C.dumps(SAMPLE).encode("utf-8"))

    def test_every_feature_file_in_the_catalogue_is_what_dumps_writes(self):
        files = sorted((CATALOGUE / "cameras").glob("*/*/*.json"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(file=path.relative_to(CATALOGUE).as_posix()):
                self.assertEqual(C.dumps(C.load_json(path)), read(path))


class WriteText(unittest.TestCase):
    def test_lf_only_on_every_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file.txt"
            C.write_text(path, "one\ntwo\n\nfour → café\n")
            data = path.read_bytes()
            self.assertEqual(data, "one\ntwo\n\nfour → café\n".encode("utf-8"))
            self.assertNotIn(b"\r", data)

    def test_says_whether_the_file_changed_and_leaves_an_equal_file_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file.txt"
            self.assertTrue(C.write_text(path, "a\n"))
            stamp = path.stat().st_mtime_ns
            self.assertFalse(C.write_text(path, "a\n"))
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            self.assertTrue(C.write_text(path, "b\n"))
            self.assertEqual(path.read_bytes(), b"b\n")

    def test_takes_a_path_as_text_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(C.write_text(str(Path(tmp) / "file.txt"), "a\n"))
            self.assertEqual((Path(tmp) / "file.txt").read_bytes(), b"a\n")

    def test_a_file_with_cr_line_endings_is_written_again_as_lf(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file.txt"
            path.write_bytes(b"a\r\nb\r\n")
            self.assertTrue(C.write_text(path, "a\nb\n"))
            self.assertEqual(path.read_bytes(), b"a\nb\n")


class Toml(unittest.TestCase):
    TOP = {"model": "MODEL-1", "count": 3, "big": 98212632, "yes": True, "no": False, "list": ["card", "ram"], "numbers": [1, 2],
           "text": "café → \"quoted\" \\ back", "lines": "one\ntwo\ttab", "empty": "", "odd key": "quoted key"}
    TABLES = [(["format"], {"name": "x/1", "build": "00ff"}),
              (["files", "appFw.so"], {"sha256": "ab" * 32, "size": 12, "update_path": "a/b/appFw.so"}),
              (["files", "plain"], {"size": 0})]

    def load(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file.toml"
            C.write_text(path, text)
            self.assertNotIn(b"\r", path.read_bytes())
            return C.load_toml(path)

    def test_dump_toml_then_load_toml_gives_the_same_values(self):
        back = self.load(C.dump_toml(self.TOP, self.TABLES, "First line.\nSecond line."))
        want = dict(self.TOP, format=self.TABLES[0][1], files={"appFw.so": self.TABLES[1][1], "plain": self.TABLES[2][1]})
        self.assertEqual(back, want)
        self.assertEqual(list(back)[:len(self.TOP)], list(self.TOP))
        self.assertIs(back["yes"], True)
        self.assertIs(back["no"], False)

    def test_dump_toml_text(self):
        text = C.dump_toml({"a": "x", "b c": 1}, [(["t", "appFw.so"], {"k": [True, "v"]})], "Why.\nHow.")
        self.assertEqual(text, '# Why.\n# How.\na = "x"\n"b c" = 1\n\n[t."appFw.so"]\nk = [true, "v"]\n')

    def test_dump_toml_without_a_comment_or_tables(self):
        self.assertEqual(C.dump_toml({"a": 1}, []), "a = 1\n")
        self.assertEqual(self.load(C.dump_toml({"a": 1}, [])), {"a": 1})

    def test_dump_toml_refuses_a_value_it_cannot_write(self):
        for bad in (1.5, None, {"a": 1}, [1.5]):
            with self.subTest(value=bad), self.assertRaises(TypeError):
                C.dump_toml({"a": bad}, [])

    def test_the_format_and_credit_blocks_survive_the_round_trip(self):
        back = self.load(C.dump_toml({"id": "x"}, C.header_tables()))
        self.assertEqual(back["format"], C.FORMAT)
        self.assertEqual(back["credit"], C.CREDIT)
        C.require_header(back, "a file")                                      # does not refuse
        self.assertIsNot(C.header_tables()[0][1], C.FORMAT)                   # copies: a caller cannot change the originals
        self.assertIsNot(C.header_tables()[1][1], C.CREDIT)

    def test_require_header_refuses_a_missing_or_changed_block(self):
        good = {"format": dict(C.FORMAT), "credit": dict(C.CREDIT)}
        C.require_header(good, "a file")
        for block in ("format", "credit"):
            for key in good[block]:
                with self.subTest(block=block, key=key):
                    bad = {b: dict(v) for b, v in good.items()}
                    bad[block][key] += "x"
                    with self.assertRaises(C.Refused):
                        C.require_header(bad, "a file")
                    del bad[block][key]
                    with self.assertRaises(C.Refused):
                        C.require_header(bad, "a file")
            with self.subTest(block=block, missing=True), self.assertRaises(C.Refused):
                C.require_header({b: v for b, v in good.items() if b != block}, "a file")
            with self.subTest(block=block, extra=True), self.assertRaises(C.Refused):
                C.require_header(dict(good, **{block: dict(good[block], extra="x")}), "a file")

    def test_firmware_toml_text_reads_back_as_its_values(self):
        files = {"b.so": {"sha256": "cd" * 32, "size": 7, "update_path": "lib/b.so"},
                 "appFw.so": {"sha256": "ab" * 32, "size": 98212632, "update_path": "dev/lib/appFw.so"}}
        text = K.firmware_text("MODEL-1", "1.00", "12345_1.2026010101", "dev/version.txt", "model1_100", files)
        back = self.load(text)
        self.assertEqual(back, {"model": "MODEL-1", "firmware": "1.00", "version_txt": "12345_1.2026010101",
                                "version_txt_path": "dev/version.txt", "extracted_as": "model1_100", "format": C.FORMAT,
                                "credit": C.CREDIT, "files": files})
        self.assertLess(text.index('[files."appFw.so"]'), text.index('[files."b.so"]'))       # files in name order
        again = K.firmware_text(back["model"], back["firmware"], back["version_txt"], back["version_txt_path"],
                                back["extracted_as"], back["files"])
        self.assertEqual(again, text)

    def test_every_firmware_toml_in_the_catalogue_is_what_the_tool_writes(self):
        files = sorted((CATALOGUE / "cameras").glob("*/*/firmware.toml"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(file=path.relative_to(CATALOGUE).as_posix()):
                fw = C.load_toml(path)
                self.assertEqual(K.firmware_text(fw["model"], fw["firmware"], fw["version_txt"], fw["version_txt_path"],
                                                 fw["extracted_as"], fw["files"], fw.get("names")), read(path))


if __name__ == "__main__":
    unittest.main()
