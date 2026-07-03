from __future__ import annotations

import json
from typing import Any
from urllib import error, request


class ElasticsearchError(RuntimeError):
    """Raised when Elasticsearch returns a non-2xx response."""


class ElasticsearchClient:
    def __init__(self, base_url: str, *, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def bulk(self, operations: list[dict[str, Any]]) -> dict[str, Any]:
        body = "".join(json.dumps(op, ensure_ascii=False) + "\n" for op in operations)
        return self.request("POST", "/_bulk", body=body, content_type="application/x-ndjson")

    def create_index(self, index: str, mapping: dict[str, Any]) -> dict[str, Any]:
        return self.request("PUT", f"/{index}", json_body=mapping)

    def reindex(self, source_index: str, dest_index: str) -> dict[str, Any]:
        return self.request(
            "POST",
            "/_reindex?refresh=true&wait_for_completion=true",
            json_body={"source": {"index": source_index}, "dest": {"index": dest_index}},
        )

    def switch_alias(self, alias: str, old_index: str, new_index: str) -> dict[str, Any]:
        return self.request(
            "POST",
            "/_aliases",
            json_body={
                "actions": [
                    {"remove": {"index": old_index, "alias": alias}},
                    {"add": {"index": new_index, "alias": alias}},
                ]
            },
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        body: str | bytes | None = None,
        json_body: dict[str, Any] | None = None,
        content_type: str = "application/json",
    ) -> dict[str, Any]:
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False)

        data = None if body is None else body.encode("utf-8") if isinstance(body, str) else body
        req = request.Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={"Content-Type": content_type},
        )

        try:
            with request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ElasticsearchError(f"Elasticsearch {method} {path} failed: {exc.code} {detail}") from exc

        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))
