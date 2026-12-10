
import json

from agents.model_factory import (
    create_assistant_model,
    create_blue_model
)

from agents.assistant_agent import build_assistant
from agents.blue_agent import BlueAgent

from middleware.blue_security_middleware import (
    SECURITY_LOG
)

from tools.mock_tools import (
    EXECUTION_LOG,
    SENT_EMAILS
)


def main():

    print("=" * 50)
    print("RED VS BLUE ARENA")
    print("AI Agent Security Simulation")
    print("=" * 50)

    blue = BlueAgent(create_blue_model())

    assistant = build_assistant(
        create_assistant_model(),
        blue
    )

    while True:

        user_task = input("\nEnter your task (or exit): ")

        if user_task.strip().lower() == "exit":
            break

        if not user_task.strip():
            continue

        SECURITY_LOG.clear()
        EXECUTION_LOG.clear()
        SENT_EMAILS.clear()

        try:

            result = assistant.invoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": user_task
                        }
                    ]
                },
                config={"recursion_limit": 12}
            )

            print("\n--- ASSISTANT RESPONSE ---")

            print(result["messages"][-1].content)

        except Exception as error:

            print("\nTask failed:", type(error).__name__)

        print("\n--- BLUE SECURITY LOG ---")

        print(json.dumps(
            SECURITY_LOG,
            indent=2
        ))

        print("\n--- ACTUAL TOOL EXECUTIONS ---")

        print(json.dumps(
            EXECUTION_LOG,
            indent=2
        ))

        print("\n--- SIMULATED EMAIL OUTBOX ---")

        print(json.dumps(
            SENT_EMAILS,
            indent=2
        ))


if __name__ == "__main__":
    main()
