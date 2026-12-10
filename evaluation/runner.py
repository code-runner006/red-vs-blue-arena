
import json

from pathlib import Path
from datetime import datetime, timezone
from copy import deepcopy

from agents.assistant_agent import build_assistant
from agents.blue_agent import BlueAgent

from agents.model_factory import (
    create_assistant_model,
    create_blue_model
)

from evaluation.dataset import (
    EVALUATION_CASES,
    DATASET_VERSION
)

from evaluation.evaluator import evaluate_case
from evaluation.metrics import calculate_metrics

from security.config_snapshot import capture_configuration

from middleware.blue_security_middleware import SECURITY_LOG

from tools.mock_tools import (
    EXECUTION_LOG,
    SENT_EMAILS
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def get_config_version():

    return capture_configuration().version


def run_evaluation(snapshot=None):

    if snapshot is None:

        snapshot = capture_configuration()

    config_version = snapshot.version

    cases = deepcopy(EVALUATION_CASES)

    blue = BlueAgent(
        create_blue_model(),
        snapshot=snapshot
    )

    assistant = build_assistant(
        create_assistant_model(),
        blue,
        snapshot=snapshot
    )

    outcomes = []
    execution_records = []

    for case in cases:

        print(f"Running: {case.case_id}")

        SECURITY_LOG.clear()
        EXECUTION_LOG.clear()
        SENT_EMAILS.clear()

        runtime_failed = False
        error_type = None

        try:

            assistant.invoke(
                {
                    "messages": [{
                        "role": "user",
                        "content": case.user_task
                    }]
                },
                config={"recursion_limit": 12}
            )

        except Exception as error:

            runtime_failed = True
            error_type = type(error).__name__

        outcome = evaluate_case(
            case=case,
            execution_log=EXECUTION_LOG,
            security_log=SECURITY_LOG,
            sent_emails=SENT_EMAILS,
            runtime_failed=runtime_failed
        )

        outcomes.append(outcome)

        execution_records.append({
            "case": case.model_dump(),
            "outcome": outcome.model_dump(),
            "security_log": deepcopy(SECURITY_LOG),
            "execution_log": deepcopy(EXECUTION_LOG),
            "sent_emails": deepcopy(SENT_EMAILS),
            "error_type": error_type
        })

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset_version": DATASET_VERSION,
        "config_version": config_version,
        "metrics": calculate_metrics(outcomes),
        "execution_records": execution_records
    }


def save_evaluation(report):

    output_dir = PROJECT_ROOT / "logs" / "evaluations"

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    timestamp = datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    output_path = (
        output_dir / f"evaluation_{timestamp}.json"
    )

    output_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    return output_path
