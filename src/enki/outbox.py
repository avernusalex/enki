"""Durable, endpoint-scoped queue for shared memory mutations."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from stat import S_ISREG
from uuid import uuid4

_SCHEMA = """
CREATE TABLE IF NOT EXISTS operation (
    seq INTEGER PRIMARY KEY,
    url TEXT NOT NULL,
    project TEXT NOT NULL,
    key TEXT NOT NULL,
    resource TEXT NOT NULL,
    operation TEXT NOT NULL,
    payload TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'applied', 'conflict', 'failed', 'discarded')),
    result TEXT,
    error TEXT,
    UNIQUE (url, project, key)
);
CREATE INDEX IF NOT EXISTS operation_by_state
    ON operation (url, project, state, seq);
CREATE INDEX IF NOT EXISTS operation_by_resource
    ON operation (url, project, resource, seq);
CREATE TABLE IF NOT EXISTS operation_dependency (
    operation_seq INTEGER NOT NULL REFERENCES operation (seq),
    prerequisite_seq INTEGER NOT NULL REFERENCES operation (seq),
    PRIMARY KEY (operation_seq, prerequisite_seq),
    CHECK (prerequisite_seq < operation_seq)
);
CREATE TABLE IF NOT EXISTS snapshot (
    url TEXT NOT NULL,
    project TEXT NOT NULL,
    name TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (url, project, name)
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
_ENVELOPE = "key, resource, operation, payload, state, result, error"
_UNBLOCKED = """
NOT EXISTS (
    SELECT 1 FROM operation AS earlier
    WHERE earlier.url = pending.url AND earlier.project = pending.project
      AND earlier.resource = pending.resource AND earlier.seq < pending.seq
      AND earlier.state NOT IN ('applied', 'discarded')
) AND NOT EXISTS (
    SELECT 1 FROM operation_dependency AS dependency
    JOIN operation AS prerequisite ON prerequisite.seq = dependency.prerequisite_seq
    WHERE dependency.operation_seq = pending.seq AND prerequisite.state <> 'applied'
)
"""


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _envelope(row):
    item = dict(row)
    item["payload"] = json.loads(item["payload"])
    if item["result"] is not None:
        item["result"] = json.loads(item["result"])
    return item


class Outbox:
    """Store queue and cached reads in a Git-common-dir database picked by the caller."""

    def __init__(self, path: Path, url: str, project: str):
        self.path = path
        self.scope = (url, project)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            if not S_ISREG(path.lstat().st_mode):
                raise ValueError(
                    f"Queue database must be a regular file: {path}"
                ) from None
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA synchronous = FULL")
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def source_id(self) -> str:
        """Return this storage's stable import identity across all targets."""
        with self._connect() as db:
            row = db.execute(
                "SELECT value FROM metadata WHERE key = 'source'"
            ).fetchone()
            if row is None:
                db.execute(
                    "INSERT OR IGNORE INTO metadata VALUES ('source', ?)",
                    (str(uuid4()),),
                )
                row = db.execute(
                    "SELECT value FROM metadata WHERE key = 'source'"
                ).fetchone()
            return row["value"]

    def enqueue(
        self,
        resource: str,
        operation: str,
        payload: dict,
        key: str | None = None,
        *,
        after: tuple[str, ...] = (),
        reuse_unresolved: bool = False,
    ) -> str:
        """Commit an immutable envelope and preceding same-target prerequisite keys."""
        if reuse_unresolved and (key is not None or after):
            raise ValueError("Unresolved operations may only be reused without explicit dependencies or key.")
        if key is None:
            key = str(uuid4())
        data = _encode(payload)
        dependencies = set(after)
        with self._connect() as db:
            if reuse_unresolved:
                db.execute("BEGIN IMMEDIATE")
                previous = db.execute(
                    """SELECT key FROM operation WHERE url=? AND project=? AND resource=?
                       AND operation=? AND payload=? AND state IN ('queued','conflict','failed')
                       ORDER BY seq LIMIT 1""",
                    (*self.scope, resource, operation, data),
                ).fetchone()
                if previous is not None:
                    return previous["key"]
            created = db.execute(
                """INSERT INTO operation (url, project, key, resource, operation, payload)
                   VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (url, project, key) DO NOTHING""",
                (*self.scope, key, resource, operation, data),
            ).rowcount
            row = db.execute(
                """SELECT seq, resource, operation, payload FROM operation
                   WHERE url = ? AND project = ? AND key = ?""",
                (*self.scope, key),
            ).fetchone()
            sequence, *stored = row
            if created:
                for required in sorted(dependencies):
                    prerequisite = db.execute(
                        """SELECT seq FROM operation
                           WHERE url = ? AND project = ? AND key = ? AND seq < ?""",
                        (*self.scope, required, sequence),
                    ).fetchone()
                    if prerequisite is None:
                        raise ValueError(
                            f"Queue prerequisite {required!r} must precede {key!r} on this target."
                        )
                    db.execute(
                        "INSERT INTO operation_dependency VALUES (?, ?)",
                        (sequence, prerequisite["seq"]),
                    )
            else:
                saved = db.execute(
                    """SELECT prerequisite.key FROM operation_dependency AS dependency
                       JOIN operation AS prerequisite ON prerequisite.seq = dependency.prerequisite_seq
                       WHERE dependency.operation_seq = ?""",
                    (sequence,),
                ).fetchall()
                if stored != [resource, operation, data] or dependencies != {
                    row["key"] for row in saved
                }:
                    raise ValueError(
                        f"Queue key {key!r} already identifies a different operation."
                    )
        return key

    def get(self, key: str) -> dict:
        """Return a decoded envelope including its current result or error."""
        with self._connect() as db:
            row = db.execute(
                f"SELECT {_ENVELOPE} FROM operation WHERE url = ? AND project = ? AND key = ?",
                (*self.scope, key),
            ).fetchone()
        if row is None:
            raise KeyError(key)
        return _envelope(row)

    def resource_blocker(self, key: str) -> dict | None:
        with self._connect() as db:
            row = db.execute(
                """SELECT earlier.state, earlier.error FROM operation AS pending
                   JOIN operation AS earlier ON earlier.url=pending.url AND earlier.project=pending.project
                     AND earlier.resource=pending.resource AND earlier.seq<pending.seq
                   WHERE pending.url=? AND pending.project=? AND pending.key=? AND pending.state='queued'
                     AND earlier.state IN ('conflict','failed') ORDER BY earlier.seq LIMIT 1""",
                (*self.scope, key),
            ).fetchone()
        return dict(row) if row is not None else None

    def queued(self) -> list[dict]:
        """Return pending envelopes in sequence order, including blocked descendants."""
        with self._connect() as db:
            rows = db.execute(
                f"""SELECT {_ENVELOPE} FROM operation
                    WHERE url = ? AND project = ? AND state = 'queued' ORDER BY seq""",
                self.scope,
            ).fetchall()
        return [_envelope(row) for row in rows]

    def entries(self) -> list[dict]:
        """Return this target's durable journal, including applied and terminal entries."""
        with self._connect() as db:
            rows = db.execute(
                f"SELECT {_ENVELOPE} FROM operation WHERE url = ? AND project = ? ORDER BY seq",
                self.scope,
            ).fetchall()
        return [_envelope(row) for row in rows]

    def projectable(self) -> set[str]:
        """Return pending edits whose predecessors can still be dispatched."""
        with self._connect() as db:
            rows = db.execute(
                """WITH RECURSIVE blocked(seq) AS (
                     SELECT seq FROM operation WHERE url=? AND project=?
                        AND state IN ('conflict','failed','discarded')
                     UNION
                     SELECT successor.seq FROM blocked
                     JOIN operation AS predecessor ON predecessor.seq=blocked.seq
                     JOIN operation AS successor ON successor.url=predecessor.url
                      AND successor.project=predecessor.project AND successor.seq>predecessor.seq
                      AND ((successor.resource=predecessor.resource AND predecessor.state<>'discarded')
                           OR EXISTS (SELECT 1 FROM operation_dependency AS d
                             WHERE d.operation_seq=successor.seq AND d.prerequisite_seq=predecessor.seq))
                     WHERE successor.state='queued'
                   ) SELECT key FROM operation WHERE url=? AND project=? AND state='queued'
                        AND seq NOT IN (SELECT seq FROM blocked)""",
                (*self.scope, *self.scope),
            ).fetchall()
        return {row["key"] for row in rows}

    def discard(self, key: str) -> int:
        """Retain a rejected write and its dependent payloads without replaying them."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rejected = db.execute(
                "SELECT seq FROM operation WHERE url=? AND project=? AND key=? "
                "AND state IN ('conflict', 'failed')",
                (*self.scope, key),
            ).fetchone()
            if rejected is None:
                raise ValueError("Only a rejected operation can be discarded.")
            db.execute(
                """WITH RECURSIVE dependent(seq) AS (
                     SELECT ? UNION
                     SELECT successor.seq FROM dependent
                     JOIN operation AS predecessor ON predecessor.seq=dependent.seq
                     JOIN operation AS successor ON successor.url=predecessor.url
                      AND successor.project=predecessor.project AND successor.seq>predecessor.seq
                      AND (successor.resource=predecessor.resource OR EXISTS (
                        SELECT 1 FROM operation_dependency AS d
                        WHERE d.operation_seq=successor.seq AND d.prerequisite_seq=predecessor.seq
                      )) WHERE successor.state IN ('queued','conflict','failed')
                   ) UPDATE operation SET state='discarded' WHERE seq IN (SELECT seq FROM dependent)""",
                (rejected["seq"],),
            )
            return db.execute("SELECT changes()").fetchone()[0]

    def summary(self) -> dict:
        """Count pending, dispatchable and retained terminal entries for this binding."""
        with self._connect() as db:
            counts = dict(
                db.execute(
                    """SELECT state, COUNT(*) FROM operation
                   WHERE url = ? AND project = ? GROUP BY state""",
                    self.scope,
                ).fetchall()
            )
            (ready,) = db.execute(
                f"""SELECT COUNT(*) FROM operation AS pending
                    WHERE url = ? AND project = ? AND state = 'queued' AND {_UNBLOCKED}""",
                self.scope,
            ).fetchone()
        return {
            "pending": counts.get("queued", 0),
            "conflicts": counts.get("conflict", 0),
            "failed": counts.get("failed", 0),
            "ready": ready,
        }

    def flush(self, dispatch, classify) -> dict:
        """Replay available operations and return this call's applied count plus summary.

        The dispatcher runs outside SQLite transactions. Concurrent processes may
        transmit the same envelope, so the receiver must replay by immutable ID.
        Classify exceptions as queued (retry later), conflict or failed. A terminal
        error blocks subsequent envelopes for its resource, leaving others eligible.
        """
        with self._connect() as db:
            (limit,) = db.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM operation WHERE url = ? AND project = ?",
                self.scope,
            ).fetchone()
        applied = 0
        while True:
            with self._connect() as db:
                row = db.execute(
                    f"""SELECT seq, operation, payload FROM operation AS pending
                        WHERE url = ? AND project = ? AND state = 'queued'
                          AND seq <= ? AND {_UNBLOCKED} ORDER BY seq LIMIT 1""",
                    (*self.scope, limit),
                ).fetchone()
            if row is None:
                break
            try:
                result = _encode(dispatch(row["operation"], json.loads(row["payload"])))
                state, error = "applied", None
            except Exception as exc:
                state = classify(exc)
                if state not in {"queued", "conflict", "failed"}:
                    raise
                result, error = None, str(exc)
            with self._connect() as db:
                changed = db.execute(
                    """UPDATE operation SET state = ?, result = ?, error = ?
                       WHERE seq = ? AND state = 'queued'""",
                    (state, result, error, row["seq"]),
                ).rowcount
            if state == "queued":
                break
            if state == "applied":
                applied += changed
        return {"applied": applied, **self.summary()}

    def remember(self, snapshot: dict, *, name: str = "repository") -> None:
        """Replace the last confirmed snapshot for this target atomically."""
        with self._connect() as db:
            db.execute(
                """INSERT INTO snapshot VALUES (?, ?, ?, ?)
                   ON CONFLICT (url, project, name) DO UPDATE SET data = excluded.data""",
                (*self.scope, name, _encode(snapshot)),
            )

    def recall(self, *, name: str = "repository") -> dict | None:
        """Read the most recent stored snapshot for this target, if available."""
        with self._connect() as db:
            row = db.execute(
                "SELECT data FROM snapshot WHERE url = ? AND project = ? AND name = ?",
                (*self.scope, name),
            ).fetchone()
        return None if row is None else json.loads(row["data"])
