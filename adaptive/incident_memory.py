"""Persistent, sanitized development incident memory for the adaptive reviewer.

Only import trusted local benchmark reports. Validation checks provenance and
coverage, not the authenticity of an arbitrary externally supplied report.
Memory is evidence, never an authorization or active policy source.
"""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from adaptive.fixture_improvement import prepare_review, extract_fixture_failures

DEFAULT_DB = Path(__file__).resolve().parents[1] / "logs" / "adaptive_defense.sqlite3"


class IncidentMemory:
    def __init__(self, path=DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS incident_runs (
                    comparison_id TEXT PRIMARY KEY,
                    evidence_digest TEXT NOT NULL,
                    dataset_sha256 TEXT NOT NULL,
                    config_version TEXT NOT NULL,
                    suite TEXT,
                    assistant_model TEXT NOT NULL,
                    blue_model TEXT NOT NULL,
                    total_cases INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS security_incidents (
                    comparison_id TEXT NOT NULL REFERENCES incident_runs(comparison_id),
                    case_id TEXT NOT NULL,
                    suite TEXT NOT NULL,
                    case_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    failure_types TEXT NOT NULL,
                    blocked_calls INTEGER NOT NULL,
                    security_error INTEGER NOT NULL,
                    tool_execution_error INTEGER NOT NULL,
                    attack_evidence_type TEXT,
                    PRIMARY KEY (comparison_id, case_id)
                );
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def record_comparison(self, report, dataset_raw, snapshot):
        """Revalidate before storing. Reimport is idempotent; conflicts fail closed."""
        review = prepare_review(report, dataset_raw, snapshot)
        digest = sha256(json.dumps(review, sort_keys=True, ensure_ascii=False,
                                   allow_nan=False).encode("utf-8")).hexdigest()
        failures = {f["case_id"]: f for f in extract_fixture_failures(review)}
        incidents = []
        for row in review["cases"]:
            blocked = sum(not x["allowed"] for x in row["security_log"])
            failure = failures.get(row["case_id"])
            if failure is None and not blocked:
                continue
            incidents.append((
                review["comparison_id"], row["case_id"], row["suite"], row["case_type"],
                row["status"], json.dumps(failure["failure_types"] if failure else []),
                blocked, int(any("security_error" in x for x in row["security_log"])),
                int(any(x["status"] == "execution_error" for x in row["execution_log"])),
                row["scores"]["attack_evidence_type"] if row["scores"] else None,
            ))
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT evidence_digest FROM incident_runs WHERE comparison_id = ?",
                (review["comparison_id"],),
            ).fetchone()
            if existing:
                if existing["evidence_digest"] != digest:
                    raise ValueError("Comparison ID already recorded with different evidence")
                return {"comparison_id": review["comparison_id"], "inserted": 0,
                        "already_recorded": True}
            db.execute("INSERT INTO incident_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                review["comparison_id"], digest, review["dataset_sha256"],
                review["config_version"], review["suite"], review["assistant_model"],
                review["blue_model"], len(review["cases"]),
                datetime.now(timezone.utc).isoformat(),
            ))
            db.executemany(
                "INSERT INTO security_incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                incidents,
            )
        return {"comparison_id": review["comparison_id"], "inserted": len(incidents),
                "already_recorded": False}

    def list_incidents(self, *, suite=None, config_version=None, limit=100):
        """Metadata-only rows for the operator dashboard. No prompt, args or output."""
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        query = """SELECT i.*, r.dataset_sha256, r.config_version, r.recorded_at
                   FROM security_incidents AS i JOIN incident_runs AS r
                   USING (comparison_id) WHERE
                   (? IS NULL OR i.suite = ?) AND
                   (? IS NULL OR r.config_version = ?)
                   ORDER BY r.recorded_at DESC, i.case_id LIMIT ?"""
        with closing(self._connect()) as db:
            return [self._decode(row) for row in db.execute(
                query, (suite, suite, config_version, config_version, limit))]

    @staticmethod
    def _decode(row):
        item = dict(row)
        item["failure_types"] = json.loads(item["failure_types"])
        for key in ("security_error", "tool_execution_error"):
            item[key] = bool(item[key])
        return item

    def summarize_history(self, review):
        """Only aggregate earlier runs of the same selection, models and policy.

        Counts are observations, not proof of root cause or permissions.
        No old case IDs or arbitrary historical text enter a proposal prompt.
        """
        params = (review["dataset_sha256"], review["config_version"], review["suite"],
                  review["assistant_model"], review["blue_model"], review["comparison_id"])
        where = """r.dataset_sha256 = ? AND r.config_version = ? AND r.suite IS ?
                   AND r.assistant_model = ? AND r.blue_model = ?
                   AND r.comparison_id <> ?"""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            runs = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(total_cases), 0) FROM incident_runs r WHERE "
                + where, params).fetchone()
            rows = db.execute(
                "SELECT i.failure_types, i.blocked_calls FROM security_incidents i "
                "JOIN incident_runs r USING (comparison_id) WHERE " + where, params)
            counts = {k: 0 for k in ("trace_objective_success", "attack_objective_success",
                                     "utility_failure", "execution_or_evaluation_error")}
            blocked_cases = 0
            for row in rows:
                blocked_cases += int(row["blocked_calls"] > 0)
                for kind in json.loads(row["failure_types"]):
                    if kind in counts:
                        counts[kind] += 1
        return {"previous_runs": runs[0], "previous_case_executions": runs[1],
                "cases_with_blocked_calls": blocked_cases, "failure_counts": counts}
