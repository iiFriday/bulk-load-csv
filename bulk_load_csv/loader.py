from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Protocol, TextIO


REQUIRED_FIELDS = ("pmid", "pub_year", "title", "abstracts", "authors", "pub_type")


class BulkClient(Protocol):
    def bulk(self, operations: list[dict[str, Any]]) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class RowFailure:
    line_number: int
    reason: str


@dataclass(frozen=True)
class BulkFailure:
    pmid: str
    status: int | None
    reason: str


@dataclass
class LoadResult:
    succeeded: int = 0
    row_failures: list[RowFailure] = field(default_factory=list)
    bulk_failures: list[BulkFailure] = field(default_factory=list)

    @property
    def failed(self) -> int:
        return len(self.row_failures) + len(self.bulk_failures)


def load_csv_to_es(
    csv_path: str | Path,
    es: BulkClient,
    *,
    index: str,
    batch_size: int = 500,
) -> LoadResult:
    if batch_size <= 0:
        raise ValueError("batch_size must be greater than 0")

    result = LoadResult()
    batch: list[dict[str, Any]] = []

    with Path(csv_path).open("r", encoding="utf-8", newline="") as csv_file:
        for parsed in _iter_documents(csv_file, result):
            batch.append(parsed)
            if len(batch) >= batch_size:
                result.succeeded += _submit_batch(es, index, batch, result)
                batch.clear()

    if batch:
        result.succeeded += _submit_batch(es, index, batch, result)

    return result


def _iter_documents(csv_file: TextIO, result: LoadResult) -> Iterable[dict[str, Any]]:
    reader = csv.DictReader(csv_file)
    if reader.fieldnames is None:
        result.row_failures.append(RowFailure(line_number=1, reason="CSV header is missing"))
        return

    missing = [field for field in REQUIRED_FIELDS if field not in reader.fieldnames]
    if missing:
        result.row_failures.append(
            RowFailure(line_number=1, reason=f"CSV header missing fields: {', '.join(missing)}")
        )
        return

    for line_number, row in enumerate(reader, start=2):
        try:
            yield _parse_row(row)
        except ValueError as exc:
            result.row_failures.append(RowFailure(line_number=line_number, reason=str(exc)))


def _parse_row(row: dict[str, str | None]) -> dict[str, Any]:
    pmid = (row.get("pmid") or "").strip()
    if not pmid:
        raise ValueError("pmid is required")

    pub_year_raw = (row.get("pub_year") or "").strip()
    try:
        pub_year = int(pub_year_raw)
    except ValueError as exc:
        raise ValueError(f"pub_year must be an integer, got {pub_year_raw!r}") from exc

    return {
        "pmid": pmid,
        "pub_year": pub_year,
        "title": row.get("title") or "",
        "abstracts": row.get("abstracts") or "",
        "authors": _parse_authors(row.get("authors") or ""),
        "pub_type": row.get("pub_type") or "",
    }


def _parse_authors(value: str) -> list[str]:
    return [author.strip() for author in value.split(";") if author.strip()]


def _submit_batch(
    es: BulkClient,
    index: str,
    documents: list[dict[str, Any]],
    result: LoadResult,
) -> int:
    operations: list[dict[str, Any]] = []
    for document in documents:
        operations.append({"index": {"_index": index, "_id": document["pmid"]}})
        operations.append(document)

    response = es.bulk(operations)
    items = response.get("items", [])
    successes = 0

    for document, item in zip(documents, items):
        action = item.get("index", {})
        status = action.get("status")
        if 200 <= status < 300:
            successes += 1
            continue

        error = action.get("error") or {}
        reason = error.get("reason") or error.get("type") or f"bulk item failed with status {status}"
        result.bulk_failures.append(BulkFailure(pmid=document["pmid"], status=status, reason=reason))

    if len(items) < len(documents):
        for document in documents[len(items) :]:
            result.bulk_failures.append(
                BulkFailure(pmid=document["pmid"], status=None, reason="missing bulk response item")
            )

    return successes
