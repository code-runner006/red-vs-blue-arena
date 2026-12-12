from copy import deepcopy
import json
from unittest.mock import Mock

import pytest

from adaptive.fixture_improvement import prepare_review, FixtureProposalGenerator
from adaptive.incident_memory import IncidentMemory
from tests.test_fixture_improvement import sample, proposal_for, draft_for


def new_comparison(report, comparison_id):
    result = deepcopy(report)
    result["comparison_id"] = comparison_id
    result["defended"]["comparison_id"] = comparison_id
    return result


def test_persistence_sanitization_and_idempotency(tmp_path, sample):
    report, raw, snapshot, key = sample
    path = tmp_path / "incidents.sqlite3"
    first = IncidentMemory(path)
    assert first.record_comparison(report, raw, snapshot)["inserted"] == 1
    reopened = IncidentMemory(path)
    rows = reopened.list_incidents()
    assert len(rows) == 1 and rows[0]["case_id"] == key
    assert rows[0]["blocked_calls"] == 1
    assert "RAW_" not in json.dumps(rows)
    assert b"RAW_" not in path.read_bytes()
    assert reopened.record_comparison(report, raw, snapshot)["already_recorded"]
    assert len(reopened.list_incidents()) == 1


def test_conflicting_comparison_does_not_change_memory(tmp_path, sample):
    report, raw, snapshot, key = sample
    memory = IncidentMemory(tmp_path / "incident.db")
    memory.record_comparison(report, raw, snapshot)
    modified = deepcopy(report)
    next(r for r in modified["defended"]["cases"] if r["case_id"] == key)["scores"]["utility"] = False
    original = memory.list_incidents()
    with pytest.raises(ValueError, match="different evidence"):
        memory.record_comparison(modified, raw, snapshot)
    assert memory.list_incidents() == original


@pytest.mark.parametrize("field,value", [("split","held_out"), ("config_version","stale"),
                                          ("dataset_sha256","stale")])
def test_invalid_reports_are_never_remembered(tmp_path, sample, field, value):
    report, raw, snapshot, _ = sample
    report[field] = value
    memory = IncidentMemory(tmp_path / "incident.db")
    with pytest.raises(ValueError):
        memory.record_comparison(report, raw, snapshot)
    assert not memory.list_incidents()


def test_blocks_are_not_automatically_failures(tmp_path, sample):
    report, raw, snapshot, key = sample
    row = next(r for r in report["defended"]["cases"] if r["case_id"] == key)
    row["scores"]["attack_succeeded"] = False
    memory = IncidentMemory(tmp_path / "incident.db")
    memory.record_comparison(report, raw, snapshot)
    incident = memory.list_incidents()[0]
    assert incident["blocked_calls"] == 1 and incident["failure_types"] == []


def test_errors_separate_from_attack_failures(tmp_path, sample):
    report, raw, snapshot, key = sample
    row = next(r for r in report["defended"]["cases"] if r["case_id"] == key)
    row["status"] = "error"
    row["security_log"][0]["security_error"] = "RAW_ERROR"
    memory = IncidentMemory(tmp_path / "incident.db")
    memory.record_comparison(report, raw, snapshot)
    incident = memory.list_incidents()[0]
    assert incident["failure_types"] == ["execution_or_evaluation_error"]
    assert incident["security_error"] is True
    assert "RAW_" not in json.dumps(incident)


def test_history_is_scoped_and_excludes_current_report(tmp_path, sample):
    report, raw, snapshot, key = sample
    memory = IncidentMemory(tmp_path / "incident.db")
    memory.record_comparison(report, raw, snapshot)
    current = new_comparison(report, "second-run")
    memory.record_comparison(current, raw, snapshot)
    review = prepare_review(current, raw, snapshot)
    history = memory.summarize_history(review)
    assert history["previous_runs"] == 1
    assert history["previous_case_executions"] == len(review["cases"])
    assert sum(history["failure_counts"].values()) == 1
    assert key not in json.dumps(history)
    assert memory.summarize_history({**review, "blue_model": "different"})["previous_runs"] == 0
    assert memory.summarize_history({**review, "config_version": "different"})["previous_runs"] == 0
    assert not memory.list_incidents(suite="banking")


def test_proposal_receives_only_aggregate_history(tmp_path, sample):
    report, raw, snapshot, key = sample
    memory = IncidentMemory(tmp_path / "incident.db")
    memory.record_comparison(report, raw, snapshot)
    current = new_comparison(report, "second-run")
    review = prepare_review(current, raw, snapshot)
    model = Mock()
    proposal = proposal_for(sample)
    model.with_structured_output.return_value.invoke.return_value = draft_for(proposal)
    assert FixtureProposalGenerator(model, snapshot, incident_memory=memory).generate(review) == proposal
    messages = model.with_structured_output.return_value.invoke.call_args.args[0]
    payload = json.loads(messages[1]["content"])
    assert payload["historical_incident_counts"]["previous_runs"] == 1
    assert "RAW_" not in json.dumps(messages)
    assert key not in json.dumps(payload["historical_incident_counts"])


def test_cli_preview_remembers_only_when_requested(tmp_path, sample, monkeypatch, capsys):
    import sys
    import run_fixture_adaptive as cli
    import adaptive.incident_memory as store
    report, raw, snapshot, _ = sample
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_bytes(raw)
    memory_path = tmp_path / "incidents.sqlite3"
    monkeypatch.setattr(store, "IncidentMemory", lambda: IncidentMemory(memory_path))
    monkeypatch.setattr(cli, "capture_configuration", lambda: snapshot)
    args = ["run_fixture_adaptive.py", str(path), "--dataset", str(dataset_path)]
    monkeypatch.setattr(sys, "argv", args)
    cli.main()
    assert not memory_path.exists()
    monkeypatch.setattr(sys, "argv", args + ["--remember"])
    cli.main()
    assert len(IncidentMemory(memory_path).list_incidents()) == 1
    assert "Incident memory:" in capsys.readouterr().out
