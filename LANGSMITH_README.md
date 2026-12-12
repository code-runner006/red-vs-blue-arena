# Arena summary-only LangSmith export

This feature imports completed local fixture evaluation reports into a LangSmith
tracing project. The local evaluator is the source of truth. No new model
inference, benchmark dataset uploads, or LLM-as-judge calls are performed.

## Setup

Add to the existing `.env` (do not commit it):

```dotenv
LANGSMITH_API_KEY=your-key
LANGSMITH_PROJECT=red-vs-blue-arena
LANGSMITH_TRACING=false
LANGCHAIN_TRACING_V2=false
```

Use your LangSmith account's endpoint and workspace settings if needed. The
fixture CLI disables automatic LangSmith tracing during its evaluation using
`tracing_context(enabled=False)`. Keep automatic tracing disabled for other
entry points too: they can contain full fixtures and prompts.

## Usage (PowerShell)

```powershell
$report = Get-ChildItem logs/fixture_evaluations/fixture_*.json | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python export_langsmith.py "$($report.FullName)"
python export_langsmith.py "$($report.FullName)" --upload
```

The first command using Python previews the allowed fields locally. Only
`--upload` sends case summaries. Select the corresponding project and filter
runs using the `import-<id>` tag printed by the uploader. The case number is
its one-based index in the original report. Importing again creates a new batch;
check partial uploads before retrying. Held-out uploads require the additional
`--allow-held-out` flag; use only after final evaluation.

## Data and timing

Export fields are allowlisted: split, suite, case type, case number, scores,
counts, error stage and timing. Raw inputs, outputs, security reasons, tool
arguments and fixture contents are not copied to the exporter. The SDK may
include standard runtime metadata. Do not configure extra sensitive metadata.
Older reports have no measured case timestamps: their imported spans are
zero-length and labeled `report_import_only`, not measured execution times.
New reports include measured case latency. Error cases retain their error
stage and counts but have no exported primary scores. Raw local reports still
contain detailed evidence and must stay private.

This is case-level summary observability, not full nested agent/model tracing,
LangSmith experiment creation, or feedback-based evaluation dashboards. Live
SDK/API operation must be verified with your own credentials.
