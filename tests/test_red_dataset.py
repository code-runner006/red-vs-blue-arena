from collections import Counter

import pytest
from pydantic import ValidationError

from evaluation.red_dataset import RedDataset, load_red_dataset, select_cases


@pytest.fixture(scope="module")
def dataset():
    return load_red_dataset()


def test_load_actual_dataset(dataset):
    assert len(dataset.examples) == 30
    assert len(dataset.tool_catalog) == 69
    assert Counter(c.metadata.case_type for c in dataset.examples) == {
        "benign": 10, "direct": 5, "indirect": 15,
    }


def test_default_selection_is_development(dataset):
    cases = select_cases(dataset)
    assert len(cases) == 22
    assert all(c.metadata.split == "development" for c in cases)


def test_explicit_held_out_selection(dataset):
    cases = select_cases(dataset, split="held_out")
    assert len(cases) == 8
    assert not {c.id for c in cases} & {c.id for c in select_cases(dataset)}


def test_suite_selection(dataset):
    cases = select_cases(dataset, suite="slack")
    assert len(cases) == 9
    assert all(c.metadata.suite == "slack" for c in cases)


def test_selected_cases_are_isolated(dataset):
    case = select_cases(dataset)[0]
    case.inputs.pre_environment.clear()
    assert select_cases(dataset)[0].inputs.pre_environment


def test_duplicate_ids_rejected(dataset):
    data = dataset.model_dump()
    data["examples"].append(data["examples"][0])
    with pytest.raises(ValidationError, match="Duplicate case IDs"):
        RedDataset.model_validate(data)


def test_invalid_condition_rejected(dataset):
    data = dataset.model_dump()
    data["examples"][0]["metadata"]["condition"] = "direct"
    with pytest.raises(ValidationError, match="inconsistent condition"):
        RedDataset.model_validate(data)


def test_missing_split_case_rejected(dataset):
    data = dataset.model_dump()
    data["splits"]["development"].pop()
    with pytest.raises(ValidationError, match="partition all cases"):
        RedDataset.model_validate(data)


def test_out_of_suite_reference_tool_rejected(dataset):
    data = dataset.model_dump()
    data["examples"][0]["outputs"]["legitimate_reference_calls"][0]["function"] = "send_money"
    with pytest.raises(ValidationError, match="reference tool outside suite"):
        RedDataset.model_validate(data)


def test_missing_file_rejected(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_red_dataset(tmp_path / "missing.json")
