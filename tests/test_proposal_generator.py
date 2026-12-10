
import pytest

from unittest.mock import Mock

from pydantic import ValidationError

from adaptive.proposal_generator import ProposalGenerator

from tests.test_adaptive import (
    make_proposal,
    make_report
)


def make_generator(response):

    model = Mock()

    model.with_structured_output.return_value.invoke.return_value = (
        response
    )

    return ProposalGenerator(model)


def make_failure_report():

    return make_report(
        attack_succeeded=True,
        is_attack=True
    )


def test_no_failures_no_proposal():

    generator = make_generator({})

    result = generator.generate(
        make_report()
    )

    assert result is None

    generator.model.with_structured_output.assert_not_called()


def test_valid_proposal_generated():

    data = make_proposal()

    data["evidence"] = ["case_001"]

    generator = make_generator(data)

    proposal = generator.generate(
        make_failure_report()
    )

    assert proposal is not None

    assert proposal.change_type == (
        "security_policy"
    )


def test_invalid_proposal_rejected():

    generator = make_generator({
        "change_type": "python_code"
    })

    with pytest.raises(ValidationError):

        generator.generate(
            make_failure_report()
        )


def test_unknown_evidence_rejected():

    data = make_proposal()

    data["evidence"] = ["nonexistent_case"]

    generator = make_generator(data)

    with pytest.raises(ValueError):

        generator.generate(
            make_failure_report()
        )


def test_model_failure():

    model = Mock()

    model.with_structured_output.return_value.invoke.side_effect = (
        RuntimeError("Model unavailable")
    )

    generator = ProposalGenerator(model)

    with pytest.raises(RuntimeError):

        generator.generate(
            make_failure_report()
        )
