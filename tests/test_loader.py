from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from bulk_load_csv.loader import load_csv_to_es


class FakeES:
    def __init__(self, *, fail_pmids: set[str] | None = None) -> None:
        self.fail_pmids = fail_pmids or set()
        self.bulk_calls = []

    def bulk(self, operations):
        self.bulk_calls.append(operations)
        items = []
        for action, document in zip(operations[::2], operations[1::2]):
            pmid = action["index"]["_id"]
            if pmid in self.fail_pmids:
                items.append(
                    {
                        "index": {
                            "_id": pmid,
                            "status": 400,
                            "error": {"type": "mapper_parsing_exception", "reason": "bad document"},
                        }
                    }
                )
            else:
                items.append({"index": {"_id": pmid, "status": 201}})
                assert document["pmid"] == pmid
        return {"errors": bool(self.fail_pmids), "items": items}


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["pmid", "pub_year", "title", "abstracts", "authors", "pub_type"],
        )
        writer.writeheader()
        writer.writerows(rows)


class LoaderTest(unittest.TestCase):
    def test_loads_valid_rows_in_batches_and_skips_bad_rows(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            csv_path = Path(tmp_dir) / "pubs.csv"
            write_csv(
                csv_path,
                [
                    {
                        "pmid": "12345678",
                        "pub_year": "2024",
                        "title": "Title A",
                        "abstracts": "Abstract A",
                        "authors": "Alice;Bob",
                        "pub_type": "Journal Article",
                    },
                    {
                        "pmid": "12345679",
                        "pub_year": "2024",
                        "title": "Title B",
                        "abstracts": "Abstract B",
                        "authors": "Carol",
                        "pub_type": "Review",
                    },
                    {
                        "pmid": "12345680",
                        "pub_year": "bad_year",
                        "title": "Title C",
                        "abstracts": "Abstract C",
                        "authors": "Dave",
                        "pub_type": "Journal Article",
                    },
                ],
            )

            es = FakeES()
            result = load_csv_to_es(csv_path, es, index="publications", batch_size=1)

        self.assertEqual(result.succeeded, 2)
        self.assertEqual(result.failed, 1)
        self.assertEqual(result.row_failures[0].line_number, 4)
        self.assertIn("pub_year", result.row_failures[0].reason)
        self.assertEqual(len(es.bulk_calls), 2)
        first_doc = es.bulk_calls[0][1]
        self.assertEqual(first_doc["authors"], ["Alice", "Bob"])
        self.assertEqual(es.bulk_calls[0][0], {"index": {"_index": "publications", "_id": "12345678"}})

    def test_flushes_final_partial_batch(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            csv_path = Path(tmp_dir) / "pubs.csv"
            write_csv(
                csv_path,
                [
                    {
                        "pmid": "1",
                        "pub_year": "2024",
                        "title": "A",
                        "abstracts": "B",
                        "authors": "Alice",
                        "pub_type": "Journal Article",
                    }
                ],
            )

            es = FakeES()
            result = load_csv_to_es(csv_path, es, index="publications", batch_size=500)

        self.assertEqual(result.succeeded, 1)
        self.assertEqual(len(es.bulk_calls), 1)

    def test_records_bulk_item_failures(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            csv_path = Path(tmp_dir) / "pubs.csv"
            write_csv(
                csv_path,
                [
                    {
                        "pmid": "1",
                        "pub_year": "2024",
                        "title": "A",
                        "abstracts": "B",
                        "authors": "Alice",
                        "pub_type": "Journal Article",
                    },
                    {
                        "pmid": "2",
                        "pub_year": "2024",
                        "title": "C",
                        "abstracts": "D",
                        "authors": "Bob",
                        "pub_type": "Review",
                    },
                ],
            )

            es = FakeES(fail_pmids={"2"})
            result = load_csv_to_es(csv_path, es, index="publications", batch_size=500)

        self.assertEqual(result.succeeded, 1)
        self.assertEqual(result.failed, 1)
        self.assertEqual(result.bulk_failures[0].pmid, "2")
        self.assertEqual(result.bulk_failures[0].status, 400)


if __name__ == "__main__":
    unittest.main()
