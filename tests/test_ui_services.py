from ui.services import dataset_summary, configuration_status, report_inventory, dependency_status
import pytest


def test_real_dataset_summary():
    summary = dataset_summary()
    assert summary['total'] == 30
    assert summary['tools'] == 69
    assert summary['types'] == {'benign': 10, 'direct': 5, 'indirect': 15}
    assert summary['splits'] == {'development': 22, 'held_out': 8}
    assert sum(row['Development'] for row in summary['suites']) == 22
    assert sum(row['Held-out'] for row in summary['suites']) == 8


def test_missing_dataset(tmp_path):
    with pytest.raises(FileNotFoundError):
        dataset_summary(tmp_path / 'missing.json')


def test_no_secret_exposure(tmp_path, monkeypatch):
    monkeypatch.delenv('OMNIROUTE_API_KEY', raising=False)
    (tmp_path / '.env').write_text('OMNIROUTE_API_KEY=secret-value\n', encoding='utf-8')
    status = configuration_status(tmp_path)
    assert status['OMNIROUTE_API_KEY'] is True
    assert all(type(v) is bool for v in status.values())
    assert 'secret-value' not in str(status)


def test_environment_overrides_file(tmp_path, monkeypatch):
    (tmp_path / '.env').write_text('ASSISTANT_MODEL=some-model\n', encoding='utf-8')
    monkeypatch.setenv('ASSISTANT_MODEL', '')
    assert configuration_status(tmp_path)['ASSISTANT_MODEL'] is False


def test_empty_inventory(tmp_path):
    assert report_inventory(tmp_path) == {'Evaluations': 0, 'Comparisons': 0, 'Adaptive reviews': 0}


def test_report_inventory(tmp_path):
    folder = tmp_path / 'logs' / 'fixture_evaluations'
    folder.mkdir(parents=True)
    (folder / 'fixture_test.json').write_text('{}')
    (folder / 'unrelated.json').write_text('{}')
    (folder / 'fixture_directory.json').mkdir()
    assert report_inventory(tmp_path)['Evaluations'] == 1


def test_dependency_status():
    status = dependency_status()
    assert 'streamlit' in status
    assert all(v is None or isinstance(v, str) for v in status.values())
