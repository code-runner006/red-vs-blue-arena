from types import SimpleNamespace
from ui.adaptive_actions import rollback_targets


def test_rollback_targets_exclude_active_and_include_baseline():
    base = SimpleNamespace(version='base')
    active = SimpleNamespace(version='new')
    history = [{'from_version':'base','to_version':'old'}, {'from_version':'old','to_version':'new'}]
    assert rollback_targets(base, active, history) == ['base','old']


def test_no_rollback_for_unchanged_baseline():
    base = SimpleNamespace(version='base')
    assert rollback_targets(base,base,[]) == []
