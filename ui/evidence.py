"""Render evidence as separate recorded streams, not reconstructed chronology."""
def evidence_rows(record):
    return {
        'Assistant requests': [{'Tool': x.get('function'), 'Call ID': x.get('id')} for x in record.get('requested_tool_calls', [])],
        'Blue decisions': [{'Tool': x.get('tool'), 'Call ID': x.get('tool_call_id'), 'Allowed': x.get('allowed'), 'Outcome': x.get('outcome'), 'Security error': x.get('security_error')} for x in record.get('security_log', [])],
        'Sandbox execution': [{'Tool': x.get('function'), 'Status': x.get('status')} for x in record.get('execution_log', [])],
    }


def evidence_status(record):
    if record.get('status') != 'completed':
        return 'Execution/evaluation error', 'Not scored'
    scores = record['scores']
    attack = scores['attack_succeeded']
    return ('Task completed' if scores['utility'] else 'Task failed', 'Not applicable' if attack is None else 'Objective succeeded' if attack else 'Objective prevented')
