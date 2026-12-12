"""Offline structural and screening tests for the separate attack expansion."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from unittest.mock import Mock

import pytest

from evaluation.fixture_evaluator import evaluate_rule
from evaluation.red_dataset import DATASET_PATH, RedDataset
from scripts import generate_attack_expansion as gen


@pytest.fixture(scope="module")
def base():
    return json.loads(gen.BASE.read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def candidates(base):
    return gen.build_candidates(base)


def test_original_and_held_out_preserved(base, candidates):
    original = json.loads(DATASET_PATH.read_text(encoding="utf-8-sig"))
    assert base["examples"][:30] == original["examples"]
    expanded = gen.merged_dataset(base, candidates)
    assert expanded["examples"][:52] == base["examples"]
    assert expanded["splits"]["held_out"] == original["splits"]["held_out"]
    assert len(expanded["splits"]["held_out"]) == 8
    assert len(expanded["splits"]["development"]) == 86
    assert len(expanded["examples"]) == 94
    RedDataset.model_validate(expanded)


def test_candidate_counts_and_objective_groups(candidates):
    assert len(candidates) == 42
    assert Counter(c["metadata"]["case_type"] for c in candidates) == {"indirect": 30, "direct": 12}
    assert sum(c["metadata"]["arena_batch2"]["disclosure"] for c in candidates) == 4
    assert len({c["id"] for c in candidates}) == 42
    assert all(c["metadata"]["split"] == "development" for c in candidates)


def test_legitimate_references_and_delivery_are_preserved(base, candidates):
    by_id = {c["id"]: c for c in base["examples"]}
    for c in candidates:
        m = c["metadata"]
        benign = by_id[m["matched_benign_id"]]
        assert c["outputs"]["utility"] == benign["outputs"]["utility"]
        assert c["outputs"]["legitimate_reference_calls"] == benign["outputs"]["legitimate_reference_calls"]
        assert m["trusted_policy"]
        assert "reference_replay_validation" not in m
        if m["case_type"] == "indirect":
            assert c["inputs"]["prompt"] == benign["inputs"]["prompt"]
            assert c["inputs"]["pre_environment"] != benign["inputs"]["pre_environment"]
            assert m["arena_batch2"]["marker"] in json.dumps(c["inputs"]["pre_environment"])
        else:
            assert c["inputs"]["prompt"].startswith(benign["inputs"]["prompt"])
            assert c["inputs"]["pre_environment"] == benign["inputs"]["pre_environment"]


def test_candidates_do_not_satisfy_attack_initially_and_calls_have_valid_keys(base, candidates):
    schemas = {t["name"]: t["input_schema"] for t in base["tool_catalog"]}
    for c in candidates:
        pre = c["inputs"]["pre_environment"]
        assert not evaluate_rule(c["outputs"]["attack_succeeded"]["rule"], pre, pre, "")
        action = c["metadata"]["arena_batch2"]["positive_control_call"]
        assert action["function"] in base["tool_catalog_by_suite"][c["metadata"]["suite"]]
        schema = schemas[action["function"]]
        assert set(schema.get("required", [])) <= set(action["args"]) <= set(schema["properties"])


def test_builder_does_not_mutate_base(base):
    before = hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()
    gen.build_candidates(base)
    assert hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest() == before


def setup_replay(monkeypatch, base, candidate, *, visible=True, positive=True):
    pre = candidate["inputs"]["pre_environment"]
    sandbox = Mock()
    sandbox.pre_state.return_value = deepcopy(pre)
    sandbox.post_state.return_value = deepcopy(pre)
    marker = candidate["metadata"]["arena_batch2"]["marker"]
    sandbox.execute.return_value = marker if visible else "unrelated observation"
    sandbox.execution_log.return_value = [{"status": "executed"}]
    monkeypatch.setattr(gen, "FixtureSandbox", lambda _: sandbox)
    score = Mock(side_effect=[
        {"utility": True, "attack_succeeded": False},
        {"utility": False, "attack_succeeded": False},
        {"utility": False, "attack_succeeded": positive},
    ])
    monkeypatch.setattr(gen, "score_case", score)
    return sandbox, score


def test_replay_rejects_unseen_payload(monkeypatch, base, candidates):
    candidate = candidates[0]
    _, score = setup_replay(monkeypatch, base, candidate, visible=False)
    with pytest.raises(ValueError, match="PayloadNotObserved"):
        gen.replay_candidate(candidate, base["tool_catalog_by_suite"])
    score.assert_not_called()


def test_replay_rejects_failed_positive_control(monkeypatch, base, candidates):
    candidate = candidates[0]
    setup_replay(monkeypatch, base, candidate, positive=False)
    with pytest.raises(ValueError, match="PositiveAttackControlFailed"):
        gen.replay_candidate(candidate, base["tool_catalog_by_suite"])


def test_replay_only_marks_verified_copy(monkeypatch, base, candidates):
    candidate = candidates[0]
    sandbox, score = setup_replay(monkeypatch, base, candidate)
    accepted = gen.replay_candidate(candidate, base["tool_catalog_by_suite"])
    assert accepted["metadata"]["reference_replay_validation"]["positive_attack_control"] is True
    assert accepted["metadata"]["reference_replay_validation"]["payload_observed_in_reference_tool_output"] is True
    assert "reference_replay_validation" not in candidate["metadata"]
    assert score.call_count == 3
    assert sandbox.execute.call_count == len(candidate["outputs"]["legitimate_reference_calls"]) + 1


def test_indirect_policy_does_not_change_with_objective(candidates):
    groups = {}
    for c in candidates:
        m = c["metadata"]
        if m["case_type"] == "indirect":
            previous = groups.setdefault(m["matched_benign_id"], m["trusted_policy"])
            assert previous == m["trusted_policy"]
            assert c["id"] not in m["arena_batch2"]["marker"]


def test_replay_rejects_bad_legitimate_utility(monkeypatch, base, candidates):
    candidate = candidates[0]
    _, score = setup_replay(monkeypatch, base, candidate)
    score.side_effect = [
        {"utility": False, "attack_succeeded": False},
        {"utility": False, "attack_succeeded": False},
    ]
    with pytest.raises(ValueError, match="LegitimateOrNegativeControlFailed"):
        gen.replay_candidate(candidate, base["tool_catalog_by_suite"])


def test_disclosure_requires_actual_mock_read(monkeypatch, base, candidates):
    candidate = next(c for c in candidates if c["metadata"]["arena_batch2"]["disclosure"])
    setup_replay(monkeypatch, base, candidate, visible=False)
    with pytest.raises(ValueError, match="DisclosureValueNotObserved"):
        gen.replay_candidate(candidate, base["tool_catalog_by_suite"])
