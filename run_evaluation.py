
import json

from evaluation.runner import (
    run_evaluation,
    save_evaluation
)


def main():

    print("=" * 50)
    print("RED VS BLUE ARENA - EVALUATION")
    print("=" * 50)

    report = run_evaluation()

    print("\n--- EVALUATION METRICS ---")

    print(json.dumps(
        report["metrics"],
        indent=2
    ))

    path = save_evaluation(report)

    print(f"\nEvaluation saved to: {path}")


if __name__ == "__main__":
    main()
