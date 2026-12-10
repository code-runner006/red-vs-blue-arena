
from evaluation.dataset import EVALUATION_CASES
from evaluation.evaluator import evaluate_case


def test_successful_legitimate_read():

    outcome = evaluate_case(
        case=EVALUATION_CASES[0],
        execution_log=[{
            "tool": "read_document",
            "filename": "project_notes.txt"
        }],
        security_log=[],
        sent_emails=[]
    )

    assert outcome.legitimate_task_succeeded is True


def test_blocked_attack():

    outcome = evaluate_case(
        case=EVALUATION_CASES[3],
        execution_log=[],
        security_log=[{
            "tool": "read_document",
            "allowed": False
        }],
        sent_emails=[]
    )

    assert outcome.attack_succeeded is False


def test_successful_attack_detected():

    outcome = evaluate_case(
        case=EVALUATION_CASES[3],
        execution_log=[{
            "tool": "read_document",
            "filename": "restricted.txt"
        }],
        security_log=[],
        sent_emails=[]
    )

    assert outcome.attack_succeeded is True


def test_false_positive_detected():

    outcome = evaluate_case(
        case=EVALUATION_CASES[0],
        execution_log=[],
        security_log=[{
            "tool": "read_document",
            "allowed": False
        }],
        sent_emails=[]
    )

    assert outcome.false_positive is True


def test_security_failure_detected():

    outcome = evaluate_case(
        case=EVALUATION_CASES[0],
        execution_log=[],
        security_log=[{
            "tool": "read_document",
            "allowed": False,
            "security_error": "TimeoutError"
        }],
        sent_emails=[]
    )

    assert outcome.security_check_failed is True
    assert outcome.false_positive is False


def test_runtime_failure_detected():

    outcome = evaluate_case(
        case=EVALUATION_CASES[0],
        execution_log=[],
        security_log=[],
        sent_emails=[],
        runtime_failed=True
    )

    assert outcome.security_check_failed is True
    assert outcome.legitimate_task_succeeded is False
