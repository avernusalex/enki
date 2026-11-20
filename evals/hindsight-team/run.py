"""Exercise shared Hindsight memory with two independent HTTP clients."""
import argparse
import json
import os
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


def request(url, key, body):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    started = perf_counter()
    with urlopen(Request(url, json.dumps(body).encode(), headers), timeout=120) as response:
        data = json.load(response)
    return data, round((perf_counter() - started) * 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8888")
    args = parser.parse_args()
    bank = f"enki-team-pilot-{uuid4().hex[:12]}"
    endpoint = f"{args.url.rstrip('/')}/v1/default/banks/{bank}/memories"
    writer = os.getenv("HINDSIGHT_WRITER_API_KEY")
    reader = os.getenv("HINDSIGHT_READER_API_KEY")
    records = [
        ("adr-seed-v2", "accepted", "main", "docs/adr/012-seed.md",
         "Accepted in PR 42: the simulation replay seed is derived from scenario ID. "
         "The test_replay_seed test verifies that a restarted scenario reproduces its run."),
        ("adr-seed-v1", "superseded", "main", "docs/adr/003-seed.md",
         "The old simulation seed policy derived replay seeds from wall-clock time. "
         "This policy was superseded by ADR-012."),
        ("seed-experiment", "draft", "experiment", "docs/experiments/seed.md",
         "Unmerged experiment: derive the simulation replay seed from worker ID."),
    ]
    items = [
        {"document_id": ident, "content": content,
         "tags": [f"status:{status}", f"branch:{branch}"],
         "metadata": {"path": path, "author": "developer-a", "fixture": "synthetic"}}
        for ident, status, branch, path, content in records
    ]
    try:
        retained, retain_ms = request(endpoint, writer, {"items": items, "async": False})
        if not retained.get("success"):
            raise SystemExit("Hindsight did not report successful retain.")
        checks = [
            ("exact", "Where is the test_replay_seed contract?"),
            ("cross_language", "Как повторить запуск симуляции после перезапуска и откуда берётся seed?"),
        ]
        passed = True
        for name, query in checks:
            data, recall_ms = request(f"{endpoint}/recall", reader, {
                "query": query, "tags": ["status:accepted", "branch:main"],
                "tags_match": "all_strict",
            })
            results = data["results"]
            documents = [item.get("document_id") for item in results]
            source_present = any(
                item.get("document_id") == "adr-seed-v2"
                and (item.get("metadata") or {}).get("path") == "docs/adr/012-seed.md"
                for item in results[:3]
            )
            ok = source_present and all(doc == "adr-seed-v2" for doc in documents)
            passed = passed and ok
            print(json.dumps({"bank": bank, "case": name, "passed": ok,
                              "documents": documents, "retain_ms": retain_ms,
                              "recall_ms": recall_ms,
                              "retain_usage": retained.get("usage")}, ensure_ascii=False))
        return 0 if passed else 1
    except HTTPError as error:
        print(f"Hindsight returned HTTP {error.code}; test bank: {bank}.")
        return 2
    except URLError as error:
        print(f"Hindsight is unreachable at {args.url}: {error.reason}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
