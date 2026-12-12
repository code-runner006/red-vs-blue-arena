"""Local trusted-operator policy registry. Never expose mutation methods as tools."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from security.config_snapshot import SecurityConfigSnapshot, validate_snapshot

DEFAULT_POLICY_DB = Path(__file__).resolve().parents[1] / "logs" / "adaptive_policy.sqlite3"


class PolicyStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else DEFAULT_POLICY_DB

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _initialize(self, db, base):
        db.execute("""CREATE TABLE IF NOT EXISTS policy_versions (
            version TEXT PRIMARY KEY, rules_json BLOB NOT NULL,
            policy_json BLOB NOT NULL, instructions BLOB NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS policy_state (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1),
            base_version TEXT NOT NULL REFERENCES policy_versions(version),
            active_version TEXT NOT NULL REFERENCES policy_versions(version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS policy_history (
            sequence INTEGER PRIMARY KEY, action TEXT NOT NULL,
            from_version TEXT NOT NULL REFERENCES policy_versions(version),
            to_version TEXT NOT NULL REFERENCES policy_versions(version),
            reviewer TEXT NOT NULL, recorded_at TEXT NOT NULL,
            evidence_json TEXT NOT NULL)""")
        if db.execute("SELECT 1 FROM policy_state").fetchone() is None:
            # Refuse to reinitialize a registry with missing state and existing history.
            if db.execute("SELECT 1 FROM policy_versions").fetchone():
                raise RuntimeError("Policy registry state is missing")
            self._insert_version(db, base)
            db.execute("INSERT INTO policy_state VALUES (1, ?, ?)", (base.version, base.version))

    @staticmethod
    def _insert_version(db, snapshot):
        db.execute("INSERT OR IGNORE INTO policy_versions VALUES (?, ?, ?, ?)",
                   (snapshot.version, snapshot.rules_json, snapshot.policy_json, snapshot.instructions))

    @staticmethod
    def _read_version(db, version, base):
        row = db.execute("SELECT * FROM policy_versions WHERE version=?", (version,)).fetchone()
        if row is None:
            raise RuntimeError("Policy version missing")
        snapshot = SecurityConfigSnapshot(row["rules_json"], row["policy_json"], row["instructions"])
        validate_snapshot(snapshot)
        if snapshot.version != version or snapshot.rules_json != base.rules_json:
            raise RuntimeError("Policy integrity or immutable rules mismatch")
        # Source restrictions must remain present even after a rollback.
        original, updated = base.get_policy(), snapshot.get_policy()
        if any(updated[k][:len(v)] != v for k, v in original.items()):
            raise RuntimeError("Base policy statements changed")
        if not snapshot.get_instructions().startswith(base.get_instructions().rstrip()):
            raise RuntimeError("Base instructions changed")
        return snapshot

    def _active(self, db, base):
        row = db.execute("SELECT * FROM policy_state WHERE singleton=1").fetchone()
        if row is None or row["base_version"] != base.version:
            raise RuntimeError("Policy registry base differs from source configuration")
        return self._read_version(db, row["active_version"], base)

    def get_active(self, base):
        validate_snapshot(base)
        if not self.path.exists():
            return base
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            return self._active(db, base)

    def list_history(self, base):
        if not self.path.exists():
            return []
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            self._active(db, base)
            rows = [dict(row) for row in db.execute(
                        "SELECT sequence, action, from_version, to_version, reviewer, recorded_at, evidence_json "
                        "FROM policy_history ORDER BY sequence DESC")]
            for row in rows:
                row["evidence"] = json.loads(row.pop("evidence_json"))
            return rows

    @staticmethod
    def _audit(db, action, active, target, reviewer, evidence):
        if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 100:
            raise ValueError("A named local reviewer is required")
        db.execute("""INSERT INTO policy_history
            (action, from_version, to_version, reviewer, recorded_at, evidence_json)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (action, active.version, target.version, reviewer.strip(),
             datetime.now(timezone.utc).isoformat(),
             json.dumps(evidence, sort_keys=True, allow_nan=False)))
        db.execute("UPDATE policy_state SET active_version=? WHERE singleton=1", (target.version,))

    def _activate(self, base, parent, candidate, reviewer, evidence):
        """Internal commit boundary: only called by benchmark-gated service."""
        validate_snapshot(candidate)
        if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 100:
            raise ValueError("A named local reviewer is required")
        if not self.path.exists() and parent != base.version:
            raise ValueError("Candidate is stale")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._initialize(db, base)
            active = self._active(db, base)
            if active.version != parent or candidate.version == active.version:
                raise ValueError("Candidate is stale or unchanged")
            self._insert_version(db, candidate)
            target = self._read_version(db, candidate.version, base)
            self._audit(db, "activate", active, target, reviewer, evidence)
        return target

    def rollback(self, base, *, target_version, expected_current, reviewer):
        """Trusted operator only; rollback to a previously activated version."""
        if not self.path.exists():
            raise ValueError("No previous policy versions")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            active = self._active(db, base)
            if active.version != expected_current or active.version == target_version:
                raise ValueError("Rollback is stale or unchanged")
            target = self._read_version(db, target_version, base)
            self._audit(db, "rollback", active, target, reviewer, {})
        return target
