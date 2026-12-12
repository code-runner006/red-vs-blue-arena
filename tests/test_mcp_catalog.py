import pytest
from tools.mcp_catalog import catalog_status, suite_catalog

@pytest.mark.parametrize('suite,count', [('slack',11), ('banking',11), ('workspace',24), ('travel',28)])
def test_catalog(suite, count):
    result = suite_catalog(suite)
    assert result['tool_count'] == len(result['tools']) == count
    assert result['execution_enabled'] is False
    assert len({t['name'] for t in result['tools']}) == count
    assert all(set(t) == {'name','description','input_schema'} for t in result['tools'])


def test_status():
    result = catalog_status()
    assert result['unique_tools'] == 69
    assert result['execution_enabled'] is False
    assert result['mode'] == 'catalog_only'


def test_invalid_suite():
    with pytest.raises(ValueError):
        suite_catalog('../config')


def test_no_shared_mutation():
    first = suite_catalog('slack')
    first['tools'].clear()
    assert len(suite_catalog('slack')['tools']) == 11


def test_transport():
    pytest.importorskip('mcp')
    import asyncio
    from check_mcp import check
    asyncio.run(check())
