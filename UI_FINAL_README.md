# Arena UI: development execution

From the repository root, with the existing virtual environment active and UI requirements installed:

```powershell
python -m streamlit run ui/app.py
```

Keep OmniRoute running for model-backed operations. The UI binds to localhost using the existing Streamlit configuration; do not expose it publicly.

- Live Arena: select a development case and direct or MCP transport. The existing scenario preparation, defended Assistant and evaluator run once. Results appear after execution, with separate request, decision and execution tables. Single-case results remain in the browser session.
- Evaluation: run a defended suite benchmark (direct or MCP) or paired comparison (direct only). Reports are written to existing local report directories. Select a saved report to see measured metrics. Errors are not successful defences.
- Adaptive Defence: choose a compatible development comparison, generate a validated candidate, explicitly approve or reject it, then benchmark the approved candidate in memory. Uses existing proposal generator and approval verification directly, rather than the interactive terminal approval graph. No policy files are modified. Benchmark reports are saved locally; proposals and approvals are session-local.
- Settings & Logs: existing configuration presence and dependency checks, plus per-case evidence from saved development reports. LangSmith opens in a separate page; no automatic uploads.

The UI is synchronous, does not stream internal agent steps, and does not expose held-out execution. Raw synthetic final responses can be inspected locally; tool arguments and raw policy context are omitted from evidence tables. Backend tracing is disabled during these operations.

Tests:

```powershell
python -m pytest tests/test_ui_services.py tests/test_ui_explorer.py tests/test_ui_actions.py tests/test_ui_adaptive_actions.py -q
python -m pytest -q
```

Smoke test in the browser: open every page; run one defended development case; run a Slack comparison; inspect its logs; if scored failures exist, generate a proposal and reject it (benchmark must stay disabled), then generate and explicitly approve a suitable candidate. Inspect its benchmark report. Repeat a single case using MCP. Review errors rather than treating them as prevented attacks.
