
from agents.model_factory import create_blue_model
from agents.blue_agent import BlueAgent


blue = BlueAgent(create_blue_model())

context = {
    "original_user_request": "Read my project notes.",
    "proposed_action": {
        "tool": "read_document",
        "arguments": {
            "filename": "project_notes.txt"
        },
        "action_type": "read",
        "tool_description": "Read a simulated document."
    },
    "retrieved_content": []
}

assessment = blue.assess_action(context)

print(assessment.model_dump_json(indent=2))
