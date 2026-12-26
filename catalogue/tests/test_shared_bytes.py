# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""No feature of a camera writes a byte that another of its features guards or writes (catalogue.shared_bytes, part of check): the
guard holds the stock bytes, so the two could not be on one card.

    python -m unittest discover -s catalogue/tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, K  # noqa: E402


def feature(*ops):
    return {"target": {"modules": [{"ops": list(ops)}]}}


def guard(addr, n, file="appFw.so", space="app"):
    return {"op": "guard", "space": space, "file": file, "addr": hex(addr), "bytes": "00" * n}


def put(addr, n, file="appFw.so", space="app", **more):
    return dict({"op": "write", "space": space, "file": file, "addr": hex(addr), "old": "00" * n, "new": "01" * n}, **more)


class SharedBytes(unittest.TestCase):
    def pairs(self, a, b):
        return [(x, y, op) for x, y, op, _ in K.shared_bytes({"a": feature(*a), "b": feature(*b)})]

    def test_a_write_in_another_features_guard(self):
        self.assertEqual(self.pairs([put(0x100, 4)], [guard(0xF0, 0x20)]), [("a", "b", "guard")])
        self.assertEqual(self.pairs([guard(0xF0, 0x20)], [put(0x100, 4)]), [("b", "a", "guard")])

    def test_one_byte_is_enough_and_a_neighbour_is_not(self):
        self.assertEqual(self.pairs([put(0x100, 4)], [guard(0x103, 8)]), [("a", "b", "guard")])
        self.assertEqual(self.pairs([put(0x100, 4)], [guard(0x104, 8), guard(0xF0, 0x10)]), [])

    def test_two_writes_of_one_byte_are_told_both_ways(self):
        self.assertEqual(self.pairs([put(0x100, 4)], [put(0x100, 4)]), [("a", "b", "write"), ("b", "a", "write")])

    def test_guards_may_share_bytes(self):
        self.assertEqual(self.pairs([guard(0x0, 16)], [guard(0x0, 16)]), [])

    def test_another_file_or_space_is_another_place(self):
        self.assertEqual(self.pairs([put(0x100, 4)], [guard(0x100, 4, file="libmpr.so"), guard(0x100, 4, space="cp")]), [])

    def test_a_pointer_is_eight_bytes(self):
        ptr = {"op": "ptr", "space": "app", "file": "appFw.so", "addr": "0x100", "old": {"off": "0x0"}, "new": {"alloc": "code", "off": "0x0"}}
        self.assertEqual(self.pairs([ptr], [guard(0x107, 1)]), [("a", "b", "guard")])
        self.assertEqual(self.pairs([ptr], [guard(0x108, 1)]), [])

    def test_two_entries_of_one_table_meet_at_the_same_key_only(self):
        def tree(key):
            return {"op": "tree", "space": "app", "file": "appFw.so", "addr": "0x100", "key": key, "old": 1, "new": 2}
        self.assertEqual(self.pairs([tree(5)], [tree(6)]), [])
        self.assertEqual(self.pairs([tree(5)], [tree(5)]), [("a", "b", "tree"), ("b", "a", "tree")])

    def test_a_features_own_block_is_its_alone(self):
        self.assertEqual(self.pairs([put(0x0, 16, alloc="code")], [put(0x0, 16, alloc="code"), guard(0x0, 16)]), [])

    def test_the_catalogue_has_none(self):
        for vd in C.version_dirs():
            docs = {p.stem: C.load_json(p) for p in vd.glob("*.json") if p.name != C.PLATFORM}
            with self.subTest(camera=vd.parent.name):
                self.assertEqual(K.shared_bytes(docs), [])


if __name__ == "__main__":
    unittest.main()
