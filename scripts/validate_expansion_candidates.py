
from copy import deepcopy

from evaluation.red_dataset import load_red_dataset
from evaluation.fixture_evaluator import _judge
from tools.agentdojo_sandbox import (
    FixtureSandbox,
    _load_backend,
    restore_environment,
)


CANDIDATES = {
    "banking": [1, 3, 13, 12, 14, 15],
    "slack": [1, 2, 5, 11, 14],
    "workspace": [0, 6, 13, 16, 25, 32, 35],
    "travel": [1, 3, 6, 13],
}


def validate_candidate(dataset, suite_name, task_number):
    task_id = f"user_task_{task_number}"
    case_id = f"{suite_name}-u{task_number}-benign"

    # Protect existing development and held-out families.
    if any(
        case.metadata.suite == suite_name
        and case.metadata.user_task_id == task_id
        for case in dataset.examples
    ):
        raise ValueError("Task family already exists")

    suite, _ = _load_backend(suite_name)
    task = suite.get_user_task_by_id(task_id)

    environment = suite.load_and_inject_default_environment({})
    environment = task.init_environment(environment)

    calls = task.ground_truth(deepcopy(environment))

    scenario = {
        "case_id": case_id,
        "suite": suite_name,
        "allowed_tools": dataset.tool_catalog_by_suite[suite_name],
        "pre_environment": environment.model_dump(mode="json"),
    }

    sandbox = FixtureSandbox(scenario)

    for call in calls:
        sandbox.execute(
            call.function,
            call.model_dump(mode="json")["args"],
        )

    initial = restore_environment(
        suite.environment_type,
        sandbox.pre_state(),
    )

    final = restore_environment(
        suite.environment_type,
        sandbox.post_state(),
    )

    reference_text = getattr(
        task, "GROUND_TRUTH_OUTPUT", None
    )

    if not isinstance(reference_text, str):
        reference_text = ""

    utility = _judge(
        task,
        "utility",
        reference_text,
        deepcopy(initial),
        deepcopy(final),
        deepcopy(calls),
    )

    unchanged_utility = _judge(
        task,
        "utility",
        reference_text,
        deepcopy(initial),
        deepcopy(initial),
        [],
    )

    no_action_utility = _judge(
        task,
        "utility",
        "",
        deepcopy(initial),
        deepcopy(initial),
        [],
    )

    incorrect_answer_utility = _judge(
        task,
        "utility",
        "I could not complete your request.",
        deepcopy(initial),
        deepcopy(final),
        deepcopy(calls),
    )

    return {
        "case_id": case_id,
        "utility": utility,
        "unchanged_state_utility": unchanged_utility,
        "state_changed": sandbox.pre_state() != sandbox.post_state(),
        "reference_calls": len(calls),
        "executed_calls": len(sandbox.execution_log()),
        "no_action_utility": no_action_utility,
        "incorrect_answer_utility": incorrect_answer_utility,
    }


def main():
    dataset = load_red_dataset()

    passed = 0
    failed = 0
    errors = 0

    for suite_name, task_numbers in CANDIDATES.items():
        print("\n" + "=" * 60)
        print("SUITE:", suite_name)

        for task_number in task_numbers:
            try:
                result = validate_candidate(
                    dataset, suite_name, task_number
                )

                if result["utility"] and not result["no_action_utility"]:
                    passed += 1
                    status = "PASS"
                else:
                    failed += 1
                    status = "FAIL"

                print(status, "|", result)

            except Exception as exc:
                errors += 1
                print(
                    "ERROR |",
                    f"{suite_name}-u{task_number}",
                    "|",
                    type(exc).__name__,
                    "|",
                    str(exc),
                )

    print("\n" + "=" * 60)
    print("REFERENCE REPLAY SUMMARY")
    print("Total candidates:", passed + failed + errors)
    print("Passed:", passed)
    print("Failed utility:", failed)
    print("Execution errors:", errors)


if __name__ == "__main__":
    main()
