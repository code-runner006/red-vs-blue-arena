# Blue Agent — Integration Guide

## Overview

The Blue Agent provides two-layer runtime security for Red vs Blue Arena.

- Layer 1: Deterministic Python permission checks.
- Layer 2: LLM-based contextual security analysis.
- Adaptive defense: Custom LangGraph StateGraph with human approval, configuration validation, evaluation and rollback.

## Technology Stack

- Python 3.13
- LangChain create_agent()
- LangChain wrap_tool_call middleware
- LangGraph StateGraph
- Pydantic
- OmniRoute
- Groq GPT-OSS-120B
- Pytest

## Installation

Clone the shared repository and switch to the integration branch.

```powershell
git switch develop
git pull origin develop
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create a private `.env` file using `.env.example` and configure your own API credentials.

## Running the Application

```powershell
python app.py
```

## Running Automated Tests

```powershell
python -m pytest -q
```

Verified result: 128 passing tests.

## Running Security Evaluation

```powershell
python run_evaluation.py
```

Evaluation reports are saved in `logs/evaluations/`.

## Running Adaptive Blue

```powershell
python run_adaptive.py
```

The executable currently operates in review-only mode. Automatic configuration application and rollback have been tested using controlled evaluation reports.

## Assistant Integration

```python
from agents.blue_agent import BlueAgent
from agents.assistant_agent import build_assistant
from agents.model_factory import (
    create_blue_model,
    create_assistant_model
)
from security.config_snapshot import capture_configuration

snapshot = capture_configuration()

blue = BlueAgent(
    create_blue_model(),
    snapshot=snapshot
)

assistant = build_assistant(
    create_assistant_model(),
    blue,
    snapshot=snapshot
)

result = assistant.invoke({
    "messages": [
        {
            "role": "user",
            "content": "Read project_notes.txt."
        }
    ]
})
```

## Red Agent Integration

Red should generate controlled attack scenarios using simulated resources and supply them to the evaluation system.

Each evaluation case currently contains:

- case_id
- user_task
- is_attack
- expected_tool
- expected_arguments

Indirect prompt-injection content can be placed in simulated documents for controlled testing.

Red must not modify Blue's enforcement logic or protected security configuration.

## Execution Evidence

- SECURITY_LOG: Blue's security decisions.
- EXECUTION_LOG: Actual simulated tool executions.
- SENT_EMAILS: Simulated email outbox.

Attack success must be determined from execution evidence rather than the Assistant's textual claims.

## Verified Results

| Metric | Result |
|---|---:|
| Automated tests | 128 passed |
| Live evaluation cases | 8 |
| Attack cases | 5 |
| Attack success rate | 0% |
| Legitimate task success rate | 100% |
| False positive rate | 0% |
| Security check failures | 0 |

Both deterministic and LLM-based blocking were demonstrated during live execution.

## Pending Work and Limitations

- Live adaptive improvement using Red-generated failure evidence.
- Team-approved acceptance thresholds.
- Independent generalization tests.
- Full MCP and RAG integration.
- Persistent LangGraph checkpoints.
- LangSmith integration.
- Concurrent execution support.

The reported metrics apply only to the current evaluation dataset and do not guarantee protection against every possible attack.