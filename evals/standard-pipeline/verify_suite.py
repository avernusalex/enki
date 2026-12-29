"""Verify the frozen sample against two downloaded parquet files and emit public inputs."""

import argparse
import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq


def verify(manifest, files):
    tasks = []
    seen = set()
    for flow, path in files.items():
        spec = manifest["datasets"][flow]
        cases = [case for case in manifest["cases"] if case["flow"] == flow]
        if len(cases) != 10:
            raise ValueError(f"{flow} has {len(cases)} cases, expected 10")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != spec["parquet_sha256"]:
                raise ValueError(f"Dataset file checksum differs for {flow}")
        wanted = {case["instance_id"] for case in cases}
        dataset_ids = set()
        records = {}
        columns = ["instance_id", "base_commit", "problem_statement"]
        parquet = pq.ParquetFile(path)
        try:
            for batch in parquet.iter_batches(batch_size=1024, columns=columns):
                for row in batch.to_pylist():
                    instance_id = row["instance_id"]
                    if instance_id in dataset_ids:
                        raise ValueError(f"Duplicate dataset ID in {path}")
                    dataset_ids.add(instance_id)
                    if instance_id in wanted:
                        records[instance_id] = row
        finally:
            parquet.close()
        for case in cases:
            instance_id = case["instance_id"]
            row = records[instance_id]
            statement = row["problem_statement"]
            fingerprint = hashlib.sha256(statement.encode()).hexdigest()
            if instance_id in seen or fingerprint != case["statement_sha256"]:
                raise ValueError(f"Duplicate ID or changed statement for {instance_id}")
            if row["base_commit"] != case["base_commit"]:
                raise ValueError(f"Changed base commit for {instance_id}")
            seen.add(instance_id)
            tasks.append({"flow": flow, **row})
    return tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fix", required=True, type=Path)
    parser.add_argument("--full", required=True, type=Path)
    args = parser.parse_args()
    manifest = json.loads(Path(__file__).with_name("suite-v1.json").read_text())
    for task in verify(manifest, {"fix": args.fix, "full": args.full}):
        print(json.dumps(task, ensure_ascii=False))


if __name__ == "__main__":
    main()
