from __future__ import annotations

import unittest

from bulk_load_csv.migration import migrate_pub_type_to_keyword


class FakeES:
    def __init__(self) -> None:
        self.calls = []

    def create_index(self, index, mapping):
        self.calls.append(("create_index", index, mapping))
        return {"acknowledged": True}

    def reindex(self, source_index, dest_index):
        self.calls.append(("reindex", source_index, dest_index))
        return {"created": 42}

    def switch_alias(self, alias, old_index, new_index):
        self.calls.append(("switch_alias", alias, old_index, new_index))
        return {"acknowledged": True}


class MigrationTest(unittest.TestCase):
    def test_migrates_pub_type_to_keyword_and_returns_count(self):
        es = FakeES()

        moved = migrate_pub_type_to_keyword(
            es,
            alias="publications",
            old_index="publications_v1",
            new_index="publications_v2",
        )

        self.assertEqual(moved, 42)
        self.assertEqual(es.calls[0][0], "create_index")
        self.assertEqual(es.calls[0][2]["mappings"]["properties"]["pub_type"], {"type": "keyword"})
        self.assertEqual(es.calls[1], ("reindex", "publications_v1", "publications_v2"))
        self.assertEqual(es.calls[2], ("switch_alias", "publications", "publications_v1", "publications_v2"))


if __name__ == "__main__":
    unittest.main()
