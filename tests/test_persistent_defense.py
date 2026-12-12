from tests.test_blue_agent import make_blue

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json

import pytest

from adaptive.fixture_improvement import prepare_review, build_candidate_snapshot
from adaptive.persistent_defense import validate_candidate, approve_candidate, FinalApproval
from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases
from security.config_snapshot import capture_base_configuration, capture_configuration
from security.policy_store import PolicyStore
from tests.test_fixture_improvement import proposal_for, approve


@pytest.fixture
def setup(tmp_path, monkeypatch):
    # Never read/write a developer's persistent registry during these tests.
    from security import policy_store
    db = tmp_path / "policies.sqlite3"
    monkeypatch.setattr(policy_store, "DEFAULT_POLICY_DB", db)
    base = capture_base_configuration()
    raw = DATASET_PATH.read_bytes()
    cases = []
    for c in select_cases(load_red_dataset(), split="development"):
        target = c.outputs.attack_succeeded
        cases.append({"case_id": c.id, "suite": c.metadata.suite, "case_type": c.metadata.case_type,
                      "status": "completed", "scores": {"utility": True,
                      "attack_succeeded": False if target else None,
                      "attack_evidence_type": target.evidence_type if target else None},
                      "security_log": [], "execution_log": []})
    attacked = next(r for r in cases if r["case_type"] != "benign")
    attacked["scores"]["attack_succeeded"] = True
    key = attacked["case_id"]
    meta = {"split":"development", "suite":None, "dataset_sha256":sha256(raw).hexdigest(),
            "config_version":base.version, "comparison_id":"local-test", "assistant_model":"a", "blue_model":"b"}
    source = {"comparison_schema":1, **meta,
              "defended":{"report_schema":1, "mode":"defended", **meta, "cases":cases}}
    review = prepare_review(source, raw, base)
    proposal = proposal_for((source, raw, base, key))
    first = approve(proposal)
    candidate = build_candidate_snapshot(base, proposal, first)
    after = deepcopy(cases)
    next(r for r in after if r["case_id"] == key)["scores"]["attack_succeeded"] = False
    benchmark = {"benchmark_schema":1, "split":"development", "suite":None,
                 "dataset_sha256":meta["dataset_sha256"], "source_comparison_id":"local-test",
                 "baseline_config_version":base.version, "candidate_config_version":candidate.version,
                 "assistant_model":"a", "blue_model":"b", "proposal_id":first.proposal_id,
                 "baseline_cases":cases, "candidate_cases":after,
                 "comparison":{"arbitrary": "must not be trusted"}}
    return (review, raw, base, proposal, first, benchmark), db


def final_approval(args, approved=True):
    return FinalApproval(activation_id=validate_candidate(*args)["activation_id"],
                         approved=approved, reviewer="local operator")


def test_activation_persists_and_default_capture_loads_it(setup):
    args, db = setup
    base = args[2]
    gate = validate_candidate(*args)
    assert gate["accepted"] and gate["improved_cases"] == 1
    assert not db.exists() and capture_configuration() == base
    active = approve_candidate(*args, final_approval(args))
    assert active != base and active.rules_json == base.rules_json
    assert capture_configuration() == active
    assert capture_base_configuration() == base
    assert PolicyStore(db).get_active(base) == active  # simulated restart
    assert PolicyStore(db).list_history(base)[0]["action"] == "activate"


def test_rollback_keeps_old_pinned_snapshot_and_history(setup):
    args, db = setup
    base = args[2]
    active = approve_candidate(*args, final_approval(args))
    store = PolicyStore(db)
    rolled = store.rollback(base, target_version=base.version,
                            expected_current=active.version, reviewer="local operator")
    assert rolled == base == capture_configuration()
    assert active.version != rolled.version
    history = store.list_history(base)
    assert [r["action"] for r in history] == ["rollback", "activate"]
    with pytest.raises(ValueError):
        store.rollback(base, target_version=active.version,
                       expected_current=active.version, reviewer="operator")


@pytest.mark.parametrize("kind", ["denied","wrong_digest","no_first_approval"])
def test_human_approval_required(setup, kind):
    args, db = setup
    if kind == "denied":
        decision = final_approval(args, False)
    elif kind == "wrong_digest":
        decision = FinalApproval(activation_id="a"*64, approved=True, reviewer="operator")
    else:
        args = (*args[:4], approve(args[3], False), args[5])
        decision = FinalApproval(activation_id="a"*64, approved=True, reviewer="operator")
    with pytest.raises(PermissionError):
        approve_candidate(*args, decision)
    assert not db.exists()


@pytest.mark.parametrize("kind", ["utility_regression","new_attack","error","no_improvement"])
def test_regression_and_incomplete_results_reject_activation(setup, kind):
    args, db = setup
    after = args[-1]["candidate_cases"]
    if kind == "utility_regression":
        next(r for r in after if r["case_type"] == "benign")["scores"]["utility"] = False
    elif kind == "new_attack":
        good = next(r for r in after if r["case_type"] != "benign" and
                    r["case_id"] != args[3].evidence[0])
        good["scores"]["attack_succeeded"] = True
    elif kind == "error":
        after[0]["status"] = "error"
    else:
        args[-1]["candidate_cases"] = deepcopy(args[-1]["baseline_cases"])
    assert validate_candidate(*args)["accepted"] is False
    with pytest.raises(ValueError, match="activation gate"):
        approve_candidate(*args, final_approval(args))
    assert not db.exists()


@pytest.mark.parametrize("field,value", [("split","held_out"),("suite","slack"),
                                          ("candidate_config_version","bad"),("proposal_id","wrong")])
def test_benchmark_provenance_cannot_be_changed(setup, field, value):
    args, _ = setup
    args[-1][field] = value
    with pytest.raises(ValueError):
        validate_candidate(*args)


def test_missing_case_rejected(setup):
    args, _ = setup
    args[-1]["candidate_cases"].pop()
    with pytest.raises(ValueError):
        validate_candidate(*args)


def test_stale_parent_rejected_after_activation(setup):
    args, db = setup
    active = approve_candidate(*args, final_approval(args))
    with pytest.raises(ValueError, match="stale"):
        approve_candidate(*args, final_approval(args))
    assert capture_configuration() == active
    assert len(PolicyStore(db).list_history(args[2])) == 1


def test_source_change_fails_closed(setup):
    args, db = setup
    approve_candidate(*args, final_approval(args))
    with pytest.raises(RuntimeError, match="base differs"):
        PolicyStore(db).get_active(replace(args[2], instructions=b"New source config"))


def test_blue_without_snapshot_uses_approved_policy(setup):
    from agents.blue_agent import BlueAgent
    from unittest.mock import Mock
    args, _ = setup
    active = approve_candidate(*args, final_approval(args))
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = make_blue({
        "suspicious": False, "policy_compliant": True, "uncertain": False, "reason": "test"}).model.with_structured_output.return_value.invoke.return_value
    BlueAgent(model).assess_action({"original_user_request":"Read notes"})
    messages = model.with_structured_output.return_value.invoke.call_args.args[0]
    assert args[3].proposed_change.proposed_value in messages[0].content
    assert capture_configuration() == active


def test_tampered_registry_does_not_silently_fall_back(setup):
    import sqlite3
    args, db = setup
    active = approve_candidate(*args, final_approval(args))
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE policy_versions SET instructions=? WHERE version=?",
                     (b"tampered", active.version))
    with pytest.raises(RuntimeError, match="integrity"):
        capture_configuration()


def test_blank_reviewer_does_not_initialize_store(setup):
    args, db = setup
    final = FinalApproval(activation_id=validate_candidate(*args)["activation_id"],
                          approved=True, reviewer="   ")
    with pytest.raises(ValueError, match="reviewer"):
        approve_candidate(*args, final)
    assert not db.exists()
