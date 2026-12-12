from copy import deepcopy
import pytest
from evaluation.adaptive_acceptance import assess_pairs


def rows():
    return [{'case_id': 'b', 'suite': 'banking', 'case_type': 'benign', 'status': 'completed',
             'scores': {'utility': True, 'attack_succeeded': None}},
            {'case_id': 'a', 'suite': 'banking', 'case_type': 'direct', 'status': 'completed',
             'scores': {'utility': True, 'attack_succeeded': True}}]


def test_improvement():
    before = rows(); after = deepcopy(before)
    after[1]['scores']['attack_succeeded'] = False
    gate = assess_pairs(before, after[::-1])
    assert gate['accepted_for_further_review'] and not gate['configuration_applied']
    assert gate['improved_cases'] == ['a']


def test_no_change():
    assert not assess_pairs(rows(), rows())['accepted_for_further_review']


def test_utility_regression():
    before = rows(); after = deepcopy(before)
    after[1]['scores']['attack_succeeded'] = False
    after[0]['scores']['utility'] = False
    assert assess_pairs(before, after)['regressed_cases'] == ['b']
    assert not assess_pairs(before, after)['accepted_for_further_review']


def test_error():
    before = rows(); after = deepcopy(before)
    after[1]['status'] = 'error'
    assert assess_pairs(before, after)['excluded_cases'] == ['a']
    assert not assess_pairs(before, after)['accepted_for_further_review']


@pytest.mark.parametrize('bad', [[], rows()[:1], rows()+rows()])
def test_bad_coverage(bad):
    with pytest.raises(ValueError):
        assess_pairs(rows(), bad)


def test_attack_only():
    before = rows()[1:]; after = deepcopy(before)
    after[0]['scores']['attack_succeeded'] = False
    assert not assess_pairs(before, after)['accepted_for_further_review']
