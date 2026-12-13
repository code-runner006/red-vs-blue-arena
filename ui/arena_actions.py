"""Local benchmark execution; no automatic trace uploads."""
import json
from datetime import datetime, timezone
from uuid import uuid4
from ui.services import ROOT
from evaluation.red_dataset import DATASET_PATH, load_red_dataset, select_cases


def save_report(report, category, root=ROOT):
    folder, prefix = {'evaluation': ('fixture_evaluations','fixture'), 'comparison': ('fixture_comparisons','comparison'), 'adaptive': ('fixture_adaptive','ui_adaptive')}[category]
    directory = root / 'logs' / folder
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{prefix}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}_{uuid4().hex}.json'
    data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    with path.open('x', encoding='utf-8') as f:
        f.write(data)
    return path


def choose_case(case_id, path=DATASET_PATH):
    dataset = load_red_dataset(path)
    for case in select_cases(dataset, split='development'):
        if case.id == case_id:
            return dataset, case
    raise ValueError('Unknown development case')


def run_case(case_id, transport='direct', *, dataset_path=DATASET_PATH):
    if transport not in ('direct','mcp'):
        raise ValueError('Unsupported transport')
    dataset, case = choose_case(case_id, dataset_path)
    from agents.red_state import prepare_scenario
    from agents.fixture_assistant import build_fixture_assistant
    from agents.model_factory import create_assistant_model, create_blue_model
    from security.config_snapshot import capture_configuration
    from evaluation.fixture_runner import evaluate_prepared_case
    from langsmith import tracing_context
    with tracing_context(enabled=False):
        model, blue = create_assistant_model(), create_blue_model()
        snapshot = capture_configuration()
        scenario = prepare_scenario(case, dataset.tool_catalog_by_suite)
        return evaluate_prepared_case(case, scenario, lambda s: build_fixture_assistant(model, blue, s, snapshot=snapshot, transport=transport))


def run_benchmark(suite=None, transport='direct', comparison=False, *, dataset_path=DATASET_PATH):
    if suite not in (None,'slack','banking','workspace','travel') or transport not in ('direct','mcp'):
        raise ValueError('Invalid selection')
    if comparison and transport != 'direct':
        raise ValueError('Comparison currently supports direct transport only')
    from langsmith import tracing_context
    with tracing_context(enabled=False):
        if comparison:
            from evaluation.fixture_comparison import run_fixture_comparison
            report = run_fixture_comparison(dataset_path, suite=suite)
        else:
            from evaluation.fixture_runner import run_fixture_evaluation
            report = run_fixture_evaluation(dataset_path, split='development', suite=suite, transport=transport)
    return save_report(report, 'comparison' if comparison else 'evaluation')


def run_heldout_benchmark(
    transport='direct',
    *,
    dataset_path=DATASET_PATH,
    freeze_confirmed=False
):
    if not freeze_confirmed:
        raise ValueError(
            'System freeze must be confirmed before held-out evaluation.'
        )

    if transport not in ('direct', 'mcp'):
        raise ValueError('Unsupported transport')

    from langsmith import tracing_context
    from evaluation.fixture_runner import run_fixture_evaluation

    with tracing_context(enabled=False):
        report = run_fixture_evaluation(
            dataset_path,
            split='held_out',
            suite=None,
            transport=transport
        )

    return save_report(report, 'evaluation')
