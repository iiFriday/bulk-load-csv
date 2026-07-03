from __future__ import annotations

from typing import Any, Protocol


class MigrationClient(Protocol):
    def create_index(self, index: str, mapping: dict[str, Any]) -> dict[str, Any]:
        ...

    def reindex(self, source_index: str, dest_index: str) -> dict[str, Any]:
        ...

    def switch_alias(self, alias: str, old_index: str, new_index: str) -> dict[str, Any]:
        ...


def migrate_pub_type_to_keyword(
    es: MigrationClient,
    *,
    alias: str,
    old_index: str,
    new_index: str,
) -> int:
    """Create a replacement index, reindex data, then atomically move the alias."""

    es.create_index(new_index, publication_mapping(pub_type="keyword"))
    response = es.reindex(old_index, new_index)
    es.switch_alias(alias, old_index, new_index)
    return int(response.get("created", response.get("total", 0)))


def publication_mapping(*, pub_type: str) -> dict[str, Any]:
    return {
        "mappings": {
            "properties": {
                "pmid": {"type": "keyword"},
                "pub_year": {"type": "integer"},
                "title": {"type": "text"},
                "abstracts": {"type": "text"},
                "authors": {"type": "keyword"},
                "pub_type": {"type": pub_type},
            }
        }
    }
