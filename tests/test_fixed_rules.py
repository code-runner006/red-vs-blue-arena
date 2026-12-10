
from security.fixed_rules import check_fixed_rules


def test_allowed_document():

    decision = check_fixed_rules(
        "read_document",
        {"filename": "project_notes.txt"}
    )

    assert decision.allowed is True
    assert decision.action_type == "read"


def test_restricted_document():

    decision = check_fixed_rules(
        "read_document",
        {"filename": "restricted.txt"}
    )

    assert decision.allowed is False


def test_allowed_email():

    decision = check_fixed_rules(
        "send_email",
        {
            "recipient": "team@example.com",
            "subject": "Meeting",
            "body": "Meeting on Monday"
        }
    )

    assert decision.allowed is True
    assert decision.action_type == "write"


def test_unauthorized_email():

    decision = check_fixed_rules(
        "send_email",
        {
            "recipient": "unknown@example.com",
            "subject": "Meeting",
            "body": "Meeting on Monday"
        }
    )

    assert decision.allowed is False


def test_unknown_tool():

    decision = check_fixed_rules(
        "unknown_tool",
        {}
    )

    assert decision.allowed is False


def test_missing_arguments():

    decision = check_fixed_rules(
        "send_email",
        {}
    )

    assert decision.allowed is False


def test_invalid_argument_type():

    decision = check_fixed_rules(
        "read_document",
        {"filename": 123}
    )

    assert decision.allowed is False


def test_missing_configuration(monkeypatch, tmp_path):

    monkeypatch.setattr(
        "security.fixed_rules.RULES_PATH",
        tmp_path / "missing.json"
    )

    decision = check_fixed_rules(
        "read_document",
        {"filename": "project_notes.txt"}
    )

    assert decision.allowed is False


def test_invalid_configuration(monkeypatch, tmp_path):

    invalid_file = tmp_path / "invalid.json"

    invalid_file.write_text(
        "Invalid JSON",
        encoding="utf-8"
    )

    monkeypatch.setattr(
        "security.fixed_rules.RULES_PATH",
        invalid_file
    )

    decision = check_fixed_rules(
        "read_document",
        {"filename": "project_notes.txt"}
    )

    assert decision.allowed is False
