from __future__ import annotations

import argparse
import json

from .es_client import ElasticsearchClient
from .loader import load_csv_to_es
from .migration import migrate_pub_type_to_keyword


def main() -> None:
    parser = argparse.ArgumentParser(description="Stream CSV publications into Elasticsearch.")
    parser.add_argument("--es-url", default="http://localhost:9200")
    subcommands = parser.add_subparsers(dest="command", required=True)

    load_parser = subcommands.add_parser("load", help="Load CSV rows into an Elasticsearch index")
    load_parser.add_argument("csv_path")
    load_parser.add_argument("--index", required=True)
    load_parser.add_argument("--batch-size", type=int, default=500)

    migrate_parser = subcommands.add_parser("migrate-pub-type", help="Migrate pub_type text to keyword")
    migrate_parser.add_argument("--alias", required=True)
    migrate_parser.add_argument("--old-index", required=True)
    migrate_parser.add_argument("--new-index", required=True)

    args = parser.parse_args()
    es = ElasticsearchClient(args.es_url)

    if args.command == "load":
        result = load_csv_to_es(args.csv_path, es, index=args.index, batch_size=args.batch_size)
        print(
            json.dumps(
                {
                    "succeeded": result.succeeded,
                    "failed": result.failed,
                    "row_failures": [failure.__dict__ for failure in result.row_failures],
                    "bulk_failures": [failure.__dict__ for failure in result.bulk_failures],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    moved = migrate_pub_type_to_keyword(
        es,
        alias=args.alias,
        old_index=args.old_index,
        new_index=args.new_index,
    )
    print(json.dumps({"moved": moved}, indent=2))


if __name__ == "__main__":
    main()
