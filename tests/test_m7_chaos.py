"""Milestone 7: full real offline chaos rehearsal, never touches live data."""
from scripts.chaos_validation import exercise


def test_isolated_chaos_scenarios_end_to_end():
    result = exercise()
    assert result['status'] == 'PASS'
    assert result['real_database_modified'] is False
    assert result['network_requests'] == 0
    assert len(result['checks']) == 6
    assert all(check['result'] == 'PASS' for check in result['checks'])
