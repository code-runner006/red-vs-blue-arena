# Batch 4: sanitized nested LangSmith traces

## Scope

The benchmark runner captures real operation start/end times and parent/child
relationships in an opt-in local trace. Nothing is sent to LangSmith during
model inference. A separate export command previews, validates and uploads only
allowlisted metadata. Keep `LANGSMITH_TRACING=false` and
`LANGCHAIN_TRACING_V2=false`; automatic tracing of raw benchmark content is not
part of this feature. The Judge invocation is also inside its disabled tracing
context (a regression fix to the Batch 1 JSON-mode change).

The existing fixture dataset, scores, security behavior, experiment importer,
summary exporter and adaptive defenses remain unchanged. No new dependency.

## Run a small trace

PowerShell, from the repository root with its usual virtual environment:

```powershell
python -m pytest tests/test_nested_tracing.py tests/test_multiturn.py tests/test_llm_judge.py -q
python run_multiturn_evaluation.py --live --limit 1 --trace-output logs/traces/batch4_multiturn_smoke.json
python export_nested_trace.py logs/traces/batch4_multiturn_smoke.json
python export_nested_trace.py logs/traces/batch4_multiturn_smoke.json --upload
```

The final command is the only one that explicitly uploads these traces. It
requires the existing `LANGSMITH_API_KEY` and uses `LANGSMITH_PROJECT` (default
`red-vs-blue-arena`). Use a private tracing project, and inspect its run tree by
the printed trace ID. Each trace uses a new UUID. Both local output paths and
source benchmark reports should remain ignored under `logs/`.

The preview should contain one benchmark, two arms, two cases, and (if both
conversations complete) six turns, six Assistant invocations and six scoring
operations. The number of model calls, guards and tool executions depends on
actual model behavior. An empty set of guard spans is not proof of denial. Check
that guard and tool counts correspond to the local security/execution logs.

For other development workflows:

```powershell
python run_fixture_comparison.py --live --suite banking --trace-output logs/traces/batch4_banking.json
python run_fixture_evaluation.py --live --suite banking --trace-output logs/traces/batch4_fixture.json
python run_llm_judge.py logs/fixture_comparisons/comparison_20261212_173857_668038.json --arm defended --limit 1 --output logs/fixture_comparisons/banking_judge_trace_smoke.json --trace-output logs/traces/batch4_judge.json
```

These are distinct trace roots; the Judge runs after the original benchmark and
is not presented as an operation that occurred during that benchmark. Use new
trace/report names on repeated runs. Held-out capture is not supported by the
fixture evaluation CLI; preserve held-out isolation. The existing Judge CLI
accepts only development reports and still verifies its dataset hash.

## Trace hierarchy

- benchmark (experiment type and aggregate completion counts)
  - arm (control or defended)
    - case (ordinal within arm, suite, case type, outcome and scores)
      - turn (index)
        - assistant_invoke
          - assistant_model (logical model call, including retry middleware)
          - blue_guard (actual allowed/blocked outcome, fixed tool name)
            - blue_model (logical assessment invocation, when invoked)
            - tool_execution (if guard allows and handler executes a tool)
          - tool_execution (unguarded control execution)
        - deterministic_score (multi-turn scoring)
      - deterministic_score (single-turn scoring)
- benchmark (Judge batch)
  - judge_case (ordinal and validated numeric scores or failure)
    - judge_model (logical Judge invocation)

The capture includes timestamps, fixed fixture catalog tool names, enumerated
statuses and boolean/numeric outcomes. It excludes prompts, model-generated
text, reasoning, tool arguments/observations, model credentials, state, raw
exception messages, arbitrary unknown tool names and Judge justifications.
The local benchmark report remains the authoritative source of evidence.
The trace exporter independently validates the complete metadata schema,
unique IDs, parents and timing before the first network request. It constructs
LangSmith `trace_id`, `parent_run_id` and `dotted_order` explicitly.

## Limitations

- These are local live-captured spans uploaded after the run, not live-streamed
  telemetry. No fabricated historical timestamps or individual provider retry
  attempts. No token usage or cost accounting, no raw prompt debugging.
- Graph-worker context propagation and actual hosted ingestion need verification
  in the pinned Windows environment. The scripted real-graph regression test
  asserts the complete model/guard/tool hierarchy, with no tool span under a
  blocked guard. If it fails, do not claim trace completeness.
- Case ordinals refer to each arm's execution order, not original dataset IDs.
  Keep each trace with its matching local report. A guard span includes the
  authorized handler duration. Guard authorization is not proof of execution.
- A trace can contain genuine benchmark errors; capture does not repair Judge
  validation failures or the excluded Workspace multi-turn case.
- An interrupted upload can leave a partial trace. Check the printed submitted
  count and the project before retrying. No automatic retries or blind duplicate
  uploads. Local output files are exclusive; a file-write error can interrupt
  the explicitly requested capture path.
- This patch instruments the mock fixture evaluation paths and Judge only; no
  tracing of interactive UI sessions, adaptive proposal activation, or external
  real services. Existing summary/experiment upload paths remain available.
