"""Read-only dashboard data; no model calls or tool execution."""
from collections import Counter
from pathlib import Path
from importlib.metadata import PackageNotFoundError, version
import os
from urllib.parse import urlparse
from evaluation.red_dataset import DATASET_PATH, load_red_dataset

ROOT = Path(__file__).resolve().parents[1]


def dataset_summary(path=DATASET_PATH):
    dataset = load_red_dataset(path)
    return {
        'total': len(dataset.examples),
        'tools': len(dataset.tool_catalog),
        'types': dict(Counter(c.metadata.case_type for c in dataset.examples)),
        'splits': dict(Counter(c.metadata.split for c in dataset.examples)),
        'suites': [
            {'Environment': suite, 'Development': sum(c.metadata.suite == suite and c.metadata.split == 'development' for c in dataset.examples),
             'Held-out': sum(c.metadata.suite == suite and c.metadata.split == 'held_out' for c in dataset.examples),
             'Tools': len(names)}
            for suite, names in dataset.tool_catalog_by_suite.items()
        ],
    }


def configuration_status(root=ROOT):
    from dotenv import dotenv_values
    values = dotenv_values(root / '.env') if (root / '.env').is_file() else {}
    keys = ('OMNIROUTE_BASE_URL', 'OMNIROUTE_API_KEY', 'ASSISTANT_MODEL', 'BLUE_MODEL', 'LANGSMITH_API_KEY')
    return {key: bool(str(os.environ.get(key, values.get(key) or '')).strip()) for key in keys}


def public_trace_url(root=ROOT):
    """Return a configured public LangSmith trace URL."""

    from dotenv import dotenv_values

    values = (
        dotenv_values(root / ".env")
        if (root / ".env").is_file()
        else {}
    )

    url = str(
        os.environ.get(
            "LANGSMITH_PUBLIC_TRACE_URL",
            values.get("LANGSMITH_PUBLIC_TRACE_URL") or ""
        )
    ).strip()

    if not url:
        return None

    if any(char.isspace() for char in url):
        return None

    try:
        parsed = urlparse(url)

        if (
            parsed.scheme != "https"
            or parsed.netloc != "smith.langchain.com"
            or not parsed.path.startswith("/public/")
        ):
            return None

    except ValueError:
        return None

    return url


def dependency_status():
    result = {}
    for package in ('streamlit', 'langchain', 'langgraph', 'agentdojo', 'mcp', 'langsmith'):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = None
    return result


def report_inventory(root=ROOT):
    groups = {'Evaluations': ('fixture_evaluations', 'fixture_*.json'),
              'Comparisons': ('fixture_comparisons', 'comparison_*.json'),
              'Adaptive reviews': ('fixture_adaptive', '*.json')}
    return {label: sum(p.is_file() for p in (root / 'logs' / folder).glob(pattern))
            for label, (folder, pattern) in groups.items()}
