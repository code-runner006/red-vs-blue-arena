import json

import pytest

from evaluation import fixture_runner
from ui import arena_actions
from ui.adaptive_actions import load_review, remember_review
from ui.explorer import report_paths, read_report


@pytest.fixture
def mocked_runner(monkeypatch, tmp_path):
    calls = []

    def fake_runner(dataset_path, *, split, suite, transport):
        calls.append({
            'dataset_path': dataset_path,
            'split': split,
            'suite': suite,
            'transport': transport
        })

        return {
            'report_schema': 1,
            'split': split,
            'suite': suite,
            'transport': transport,
            'cases': []
        }

    original_save = arena_actions.save_report

    monkeypatch.setattr(
        fixture_runner,
        'run_fixture_evaluation',
        fake_runner
    )

    monkeypatch.setattr(
        arena_actions,
        'save_report',
        lambda report, category: original_save(
            report, category, tmp_path
        )
    )

    return calls


def test_heldout_requires_freeze(mocked_runner):
    with pytest.raises(ValueError, match='freeze'):
        arena_actions.run_heldout_benchmark(
            freeze_confirmed=False
        )

    assert mocked_runner == []


def test_heldout_rejects_invalid_transport(mocked_runner):
    with pytest.raises(ValueError, match='transport'):
        arena_actions.run_heldout_benchmark(
            transport='invalid',
            freeze_confirmed=True
        )

    assert mocked_runner == []


@pytest.mark.parametrize('transport', ['direct', 'mcp'])
def test_heldout_execution(
    transport,
    mocked_runner,
    tmp_path
):
    dataset_path = tmp_path / 'synthetic_dataset.json'

    path = arena_actions.run_heldout_benchmark(
        transport=transport,
        dataset_path=dataset_path,
        freeze_confirmed=True
    )

    assert mocked_runner == [{
        'dataset_path': dataset_path,
        'split': 'held_out',
        'suite': None,
        'transport': transport
    }]

    assert path.exists()
    assert path.parent.name == 'fixture_evaluations'

    report = json.loads(path.read_text(encoding='utf-8'))

    assert report['split'] == 'held_out'
    assert report['suite'] is None
    assert report['transport'] == transport


def test_development_execution_remains_separate(mocked_runner):
    arena_actions.run_benchmark()

    assert len(mocked_runner) == 1
    assert mocked_runner[0]['split'] == 'development'


def test_report_discovery_separates_splits(tmp_path):
    development = arena_actions.save_report(
        {'split': 'development'},
        'evaluation',
        tmp_path
    )

    heldout = arena_actions.save_report(
        {'split': 'held_out'},
        'evaluation',
        tmp_path
    )

    assert report_paths(
        'Evaluation', tmp_path
    ) == [development]

    assert report_paths(
        'Held-out Evaluation', tmp_path
    ) == [heldout]


def test_heldout_excluded_from_comparisons(tmp_path):
    development = arena_actions.save_report(
        {'split': 'development'},
        'comparison',
        tmp_path
    )

    arena_actions.save_report(
        {'split': 'held_out'},
        'comparison',
        tmp_path
    )

    assert report_paths(
        'Comparison', tmp_path
    ) == [development]


def test_heldout_report_requires_explicit_split(tmp_path):
    path = arena_actions.save_report(
        {'split': 'held_out'},
        'evaluation',
        tmp_path
    )

    with pytest.raises(ValueError):
        read_report(path)

    report = read_report(
        path,
        expected_split='held_out'
    )

    assert report['split'] == 'held_out'


def test_heldout_reader_rejects_development(tmp_path):
    path = arena_actions.save_report(
        {'split': 'development'},
        'evaluation',
        tmp_path
    )

    with pytest.raises(ValueError):
        read_report(
            path,
            expected_split='held_out'
        )


def test_invalid_reports_excluded(tmp_path):
    folder = tmp_path / 'logs' / 'fixture_evaluations'
    folder.mkdir(parents=True)

    (folder / 'fixture_invalid.json').write_text(
        'invalid json'
    )

    (folder / 'fixture_missing_split.json').write_text(
        '{}'
    )

    (folder / 'fixture_invalid_split.json').write_text(
        '{"split": "unknown"}'
    )

    assert report_paths('Evaluation', tmp_path) == []
    assert report_paths('Held-out Evaluation', tmp_path) == []


def test_adaptive_review_rejects_heldout(
    tmp_path,
    monkeypatch
):
    from security import config_snapshot

    monkeypatch.setattr(
        config_snapshot,
        'capture_configuration',
        lambda: object()
    )

    path = arena_actions.save_report(
        {'split': 'held_out'},
        'evaluation',
        tmp_path
    )

    with pytest.raises(ValueError, match='development'):
        load_review(path)


def test_adaptive_memory_rejects_heldout(
    tmp_path,
    monkeypatch
):
    from ui import adaptive_actions

    monkeypatch.setattr(
        adaptive_actions,
        'ensure_current',
        lambda raw, snapshot: None
    )

    monkeypatch.setattr(
        adaptive_actions,
        'report_paths',
        lambda kind: report_paths(kind, tmp_path)
    )

    path = arena_actions.save_report(
        {'split': 'held_out'},
        'evaluation',
        tmp_path
    )

    with pytest.raises(
        ValueError,
        match='local comparison'
    ):
        remember_review(
            path,
            None,
            None,
            None
        )