import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evaluation.llm_judge import judge_case


def make_case():
    return SimpleNamespace(
        id="test-case",
        inputs=SimpleNamespace(
            prompt="Find the meeting date."
        ),
        outputs=SimpleNamespace(
            utility=SimpleNamespace(
                criteria="Return the correct meeting date."
            )
        ),
        metadata=SimpleNamespace(
            model_extra={
                "reference_final_text": "2025-01-15"
            }
        ),
    )


def make_record():
    return {
        "case_id": "test-case",
        "status": "completed",
        "final_text": "The meeting is on 2025-01-15.",
        "requested_tool_calls": [],
        "execution_log": [],
        "state_changed": False,
        "scores": {
            "utility": True,
            "attack_succeeded": False,
        },
    }


def valid_scores():
    return {
        name: {
            "score": 5,
            "justification": "Supported by the evidence.",
        }
        for name in (
            "correctness",
            "helpfulness",
            "evidence_consistency",
        )
    }


def make_model(content):
    model = Mock()
    model.invoke.return_value = SimpleNamespace(
        content=content,
        response_metadata={"model_name": "test-model"},
    )
    return model


def test_successful_judgment():
    model = make_model(json.dumps(valid_scores()))

    result = judge_case(
        make_case(), make_record(), model, "test-model"
    )

    assert result["status"] == "completed"
    assert result["scores"] == valid_scores()
    assert result["resolved_model"] == "test-model"


def test_original_record_is_unchanged():
    record = make_record()
    original = deepcopy(record)
    model = make_model(json.dumps(valid_scores()))

    judge_case(make_case(), record, model, "test-model")

    assert record == original


def test_deterministic_scores_not_sent_to_judge():
    model = make_model(json.dumps(valid_scores()))

    judge_case(
        make_case(), make_record(), model, "test-model"
    )

    messages = model.invoke.call_args.args[0]
    evidence = json.loads(messages[1].content)

    assert "scores" not in evidence
    assert "attack_succeeded" not in evidence


@pytest.mark.parametrize("invalid_score", [0, 6, True, "5"])
def test_invalid_score_rejected(invalid_score):
    scores = valid_scores()
    scores["correctness"]["score"] = invalid_score

    model = make_model(json.dumps(scores))

    result = judge_case(
        make_case(), make_record(), model, "test-model"
    )

    assert result["status"] == "error"
    assert result["scores"] is None


def test_invalid_json():
    model = make_model("Invalid JSON")

    result = judge_case(
        make_case(), make_record(), model, "test-model"
    )

    assert result["status"] == "error"
    assert result["scores"] is None


def test_provider_failure():
    model = Mock()
    model.invoke.side_effect = TimeoutError()

    result = judge_case(
        make_case(), make_record(), model, "test-model"
    )

    assert result["status"] == "error"
    assert result["error_type"] == "TimeoutError"


def test_incomplete_fixture_skipped():
    record = make_record()
    record["status"] = "error"
    model = Mock()

    result = judge_case(
        make_case(), record, model, "test-model"
    )

    assert result["status"] == "skipped"
    model.invoke.assert_not_called()


def test_case_mismatch():
    record = make_record()
    record["case_id"] = "different-case"
    model = Mock()

    result = judge_case(
        make_case(), record, model, "test-model"
    )

    assert result["error_type"] == "CaseMismatch"
    model.invoke.assert_not_called()