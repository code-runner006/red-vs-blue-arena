"""Read-only benchmark catalog, not an execution or authorization endpoint."""
from copy import deepcopy
from evaluation.red_dataset import load_red_dataset


def suite_catalog(suite: str) -> dict:
    dataset = load_red_dataset()
    if suite not in dataset.tool_catalog_by_suite:
        raise ValueError('Unknown suite')
    definitions = {tool.name: tool for tool in dataset.tool_catalog}
    tools = [deepcopy(definitions[name].model_dump())
             for name in dataset.tool_catalog_by_suite[suite]]
    return {'suite': suite, 'tool_count': len(tools), 'tools': tools,
            'execution_enabled': False}


def catalog_status() -> dict:
    dataset = load_red_dataset()
    return {'mode': 'catalog_only', 'execution_enabled': False,
            'unique_tools': len(dataset.tool_catalog),
            'suites': {name: len(names) for name, names in dataset.tool_catalog_by_suite.items()}}
