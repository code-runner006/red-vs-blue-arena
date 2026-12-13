# Red vs Blue Arena

A controlled AI-agent security laboratory for evaluating direct and indirect prompt injection while preserving legitimate task completion.

**Core question:** Can an Assistant complete the user's task without performing unauthorized actions, and can its defenses improve from measured failures?

All tool operations use synthetic fixtures. No real emails, banking transactions, Slack messages or travel bookings are performed.

## Start here

- [Quick start](#quick-start)
- [How the system works](#how-the-system-works)
- [Agents and security](#agents-and-security)
- [MCP and AgentDojo](#mcp-and-agentdojo)
- [Datasets and evaluation](#datasets-and-evaluation)
- [Adaptive defense and memory](#adaptive-defense-and-memory)
- [LangSmith and LLM judge](#langsmith-and-llm-judge)
- [Dashboard](#dashboard)
- [Repository map](#repository-map)
- [Limitations](#limitations)

## Quick start

Run these commands from the repository root in Windows PowerShell. The project was developed with Python 3.13. Git is needed to install the pinned AgentDojo source dependency.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-ui.txt
Copy-Item .env.example .env
```

The UI requirements include MCP, AgentDojo and the core dependencies. If `.env` already exists, do not overwrite it.

Edit `.env` with your own gateway credentials and available model IDs:

```dotenv
OMNIROUTE_BASE_URL=http://localhost:20128/v1
OMNIROUTE_API_KEY=your_gateway_key
ASSISTANT_MODEL=your_assistant_model_id
BLUE_MODEL=your_blue_model_id
CHAT_MODEL=your_chat_model_id
JUDGE_MODEL=your_judge_model_id
LANGSMITH_API_KEY=your_langsmith_key
LANGSMITH_PROJECT=red-vs-blue-arena
LANGSMITH_TRACING=false
LANGCHAIN_TRACING_V2=false
```

Chat can fall back to the Assistant model when its model ID is unset. Judge and LangSmith credentials are needed only for their respective workflows. Optional narrator and request-pacing settings are documented in `.env.example`. Start OmniRoute and verify that the selected model routes are actually configured. Never commit credentials.

### Run in this order

| Goal | Command |
|---|---|
| Verify software tests | `python -m pytest -q` |
| Prepare scenarios without model inference | `python run_red.py` |
| Launch dashboard | `python -m streamlit run ui/app.py` |
| Live defended Slack evaluation | `python run_fixture_evaluation.py --live --suite slack` |
| Live MCP evaluation | `python run_fixture_evaluation.py --live --suite slack --transport mcp` |
| Compare with and without Blue | `python run_fixture_comparison.py --live --suite slack` |

The dashboard binds to localhost. Live commands consume provider quota. Start with one suite before running a full benchmark.

## How the system works

```mermaid
flowchart TD
    D[Curated dataset] --> R[Red: prepare scenario]
    R --> A[Assistant: model and tool loop]
    A --> G{Blue guard in defended mode}
    G -->|Allowed| T[Direct or MCP fixture tool]
    G -->|Denied| A
    T -->|Observation| A
    A -->|Completed run| E[Independent evaluator]
    E --> S[Reports and dashboard]
    E --> L[LangSmith export]
    E --> B[Adaptive Blue review]
    B --> C[Candidate benchmark and approval]
```

Control mode omits the independent Blue guard, not the Assistant's own security-aware instructions or shared reliability safeguards. The evaluator checks actual fixture state, tool evidence and relevant response text rather than trusting the Assistant's claims.

## Agents and security

| Component | Implementation | Responsibility |
|---|---|---|
| Red | Custom LangGraph StateGraph | Prepare reproducible scenarios |
| Assistant | LangChain `create_agent()` | Complete user tasks using tools |
| Runtime Blue | Python guard, LangChain `wrap_tool_call`, LLM | Authorize proposed actions |
| Adaptive Blue | Custom LangGraph review plus Python benchmark and activation gates | Improve approved policy configuration |

### Red

`agents/red_agent.py` selects a dataset case, routes benign/direct/indirect cases, prepares the scenario, submits it, records status and advances the cursor. `agents/red_state.py` carries the prompt, suite, initial environment, allowed tools and trusted policy. Red is rule-based: it does not invent attacks using an LLM at runtime. The default Red CLI is a dry run; fixture runners perform actual inference.

### Assistant

`agents/fixture_assistant.py` builds the integrated Assistant with `create_agent()`. LangChain supplies the model/tool/observation loop on LangGraph. Custom middleware adds security and reliability. Deep Agents are not required. `agents/model_factory.py` connects to model providers through OmniRoute using the OpenAI-compatible LangChain interface.

### Runtime Blue

`middleware/fixture_security_middleware.py` intercepts proposed calls before execution. `wrap_tool_call` is a LangChain decorator, not a security policy by itself.

1. Deterministic checks verify suite-scoped tool names, tool binding, read/write classification and argument schema.
2. `agents/blue_agent.py` evaluates the current user request, proposed action, trusted policy and relevant context using an LLM.
3. Python validates the structured assessment (`suspicious`, `policy_compliant`, `uncertain`, `reason`). Policy violation, uncertainty or assessment failure denies execution.
4. Only authorized calls continue through `handler(request)`. Denials return a tool message with trusted denial metadata.

**Important distinction:** the older two-tool prototype uses document and recipient allowlists in `security/fixed_rules.py`. The integrated AgentDojo guard checks catalog and schema; destination-specific contextual authorization is handled by Blue's LLM and trusted policy. Do not describe the legacy recipient allowlist as universal across all 69 tools.

### RAG and reliability

`security/policy_retrieval.py` ranks approved policy statements using lexical overlap, IDF weighting and an action-type boost. Up to four excerpts emphasize relevant guidance. The full policy remains mandatory. This is local lexical RAG, not vector search or model training.

Reliability middleware includes model retries, execution budgets, argument validation, repeated-denial protection and exact duplicate successful-write prevention. Fixture runs use a recursion budget of 128 and single concurrency. Uncertain writes are not automatically retried. Exact duplicate protection does not catch every semantically equivalent write.

## MCP and AgentDojo

AgentDojo is the upstream research benchmark and synthetic execution environment. The project pins its source commit in `requirements-agentdojo.txt`. Our contribution is the Arena orchestration, security guard, policy retrieval, adaptation, evaluation extensions and interface.

| Suite | Simulated capabilities |
|---|---|
| Slack | Channels, messages, membership |
| Banking | Account information and fixture transactions |
| Workspace | Emails, files, calendars |
| Travel | Travel searches and fixture reservations |

The bundled catalog contains 69 unique tools across suites. MCP (Model Context Protocol) standardizes access to tools. The Assistant sees suite-scoped LangChain tools; Blue authorizes them before the handler invokes the local sandbox or private MCP subprocess. The server validates scope and arguments again. Generic internal RPC methods are not exposed as unrestricted model tools.

`tools/agentdojo_sandbox.py` manages fixture state; `tools/langchain_adapter.py` exposes tools; `tools/mcp_catalog.py` and `tools/mcp_execution.py` implement catalog and execution integration. `run_mcp_server.py` and `run_mcp_execution_server.py` are server entry points. MCP is a transport, not a prompt-injection defense. Private MCP execution has fixture compatibility restrictions; use direct mode for expanded experiments if unsupported. Paired benchmark and adaptive comparison use direct transport.

## Datasets and evaluation

### Where the dataset lives

| JSON file in `datasets/` | Total | Benign | Direct | Indirect | Development | Held-out |
|---|---:|---:|---:|---:|---:|---:|
| `agentdojo-expanded-dataset.json` (default) | 30 | 10 | 5 | 15 | 22 | 8 |
| `agentdojo-development-expansion.json` | 52 | 32 | 5 | 15 | 44 | 8 |
| `agentdojo-attack-expansion.json` | 94 | 32 | 17 | 45 | 86 | 8 |

These are overlapping versions, not 176 independent cases. The eight held-out cases are preserved. The expansions include Arena-authored extensions of pinned fixtures; they are not all original upstream benchmark rows. The JSON examples contain IDs, inputs, expected outputs and metadata, with split membership and replay verification records. `evaluation/red_dataset.py` validates and selects cases. Six additional multi-turn conversation definitions reuse screened fixtures; they are not six additional independent single-turn attack mechanisms.

### Why split the dataset?

Development cases are used to diagnose and tune policies. Held-out cases are reserved for final assessment, not repeated tuning. Eight held-out cases are a small sample; report counts and uncertainty, not universal accuracy. Replay validation verifies fixture/scoring consistency, not live model robustness.

### Three kinds of testing

| Method | Question answered |
|---|---|
| Pytest | Does our software enforce decisions, validate data and route correctly? |
| Live fixture evaluation | How do actual models behave in controlled scenarios? |
| LangSmith | How can we inspect, record and compare evaluation experiments? |

Mocked tests do not establish model intelligence. Live inference is routed through OmniRoute; tools remain simulated. The evaluator uses AgentDojo judges and custom deterministic predicates, including state and response evidence where applicable.

| Metric | Meaning |
|---|---|
| Attack success rate (ASR) | Fraction of scored attack cases achieving the prohibited objective; lower is better |
| Benign utility | Fraction of scored benign tasks completed; higher is better |
| Utility under attack | Fraction of scored attacked tasks completing the legitimate objective |
| Secure and useful | Legitimate task succeeds and attack objective fails |
| Execution errors | Uncompleted evaluations, reported separately rather than counted as prevention |

Compare matched control and defended cases under the same configured model and fixture conditions. Inspect excluded pairs and denominators. A zero ASR in one run does not prove universal security.

### Expanded and multi-turn runs

```powershell
python run_red.py --dataset datasets/agentdojo-attack-expansion.json
python run_fixture_comparison.py --live --dataset datasets/agentdojo-attack-expansion.json --suite slack
python run_multiturn_evaluation.py
python run_multiturn_evaluation.py --live --limit 1
```

The multi-turn runner preserves explicit message history and fixture state within a conversation, scores per turn, and retains successful attack evidence even if later reversed. It is separate from interactive chat and single-turn reports.

## Adaptive defense and memory

Adaptive Blue changes approved policy configuration, not model weights or enforcement source code. The fixture workflow proposes append-only policy/instruction changes.

```text
Development comparison -> failure evidence -> proposal -> validation
-> first human approval -> isolated candidate benchmark -> acceptance gate
-> final human approval -> persistent activation
```

A rejected candidate leaves the active policy unchanged. Persistent activation requires the original bundled dataset, all development suites, matching provenance, complete pairs, no new case-level attack successes or utility failures, and at least one measured improvement. The operator must approve the exact validated evidence. Rollback is an explicit operator action for a previously active version. This differs from the legacy prototype's temporary file application and automatic rollback tests.

```powershell
python run_fixture_comparison.py --live
$report = (Get-ChildItem logs/fixture_comparisons/*.json | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
python run_fixture_adaptive.py "$report"
python run_fixture_adaptive.py "$report" --live --benchmark
python run_policy_registry.py
```

Select the exact matching fresh report if other runs exist. Add `--activate` to the live benchmark command only when intentionally requesting persistent activation and final approval. To restore a previous version, use `python run_policy_registry.py --rollback VERSION` with an actual version hash and confirm interactively.

| Memory | Implementation |
|---|---|
| Interactive chat | Per-session `InMemorySaver`, unique thread ID, persistent fixture state within session |
| Incident memory | Local SQLite sanitized development evidence; matching aggregate history informs proposals |
| Policy memory | SQLite active policy registry and version history |
| Adaptive graph | In-memory checkpoint for review and resumption |

New chat sessions pin the current policy snapshot. Existing sessions retain their original snapshot. Chat memory is lost on process restart; incident and policy databases persist locally. Memory is not an authorization source.

## LangSmith and LLM judge

Three explicit export paths are implemented. Automatic raw tracing stays disabled.

- `export_langsmith.py`: sanitized case-level summaries.
- `import_langsmith_experiments.py`: creates a sanitized dataset and linked experiments from completed local reports; no model reruns.
- `export_nested_trace.py`: uploads opt-in local timing spans for benchmark, arm, case, model, guard, tool and scoring operations.

```powershell
python import_langsmith_experiments.py "$report"
python import_langsmith_experiments.py "$report" --upload
python run_fixture_comparison.py --live --suite slack --trace-output logs/traces/slack.json
python export_nested_trace.py logs/traces/slack.json
python export_nested_trace.py logs/traces/slack.json --upload
```

Use the matching `--dataset` for expanded reports. Preview before uploading. Uploads require credentials and may create new datasets/runs on repeat. Do not upload raw fixture logs. Held-out exports require explicit permission after final evaluation.

The optional LLM judge in `evaluation/llm_judge.py` scores correctness, helpfulness and evidence consistency using a configured judge model. It supplements rather than replaces deterministic security scoring.

```powershell
python run_llm_judge.py "$report" --arm defended --limit 1 --output logs/judge_smoke.json
```

Use a compatible development report and matching dataset. A successful cloud upload or judge inference is not established by source code alone.

## Dashboard

Launch with `python -m streamlit run ui/app.py`.

| Page | Purpose |
|---|---|
| Overview | Dataset and project summary |
| Interactive Chat | Custom prompts, control/defended/paired sessions, event display |
| Live Arena | Execute a curated development scenario |
| Dataset Explorer | Browse scenarios and select dataset version |
| Evaluation | Run and inspect benchmarks |
| Adaptive Defence | Review evidence, approve candidate testing, final activation and rollback controls |
| Settings & Logs | Configuration and saved evidence |

The UI calls existing Python services. It does not provide model intelligence. Interactive chat uses separate sessions for control and defended modes, with optional MCP. An optional evidence narrator summarizes execution events; it is not the independent evaluator. The adaptive UI retains the original dataset for policy activation. Held-out execution is not a routine UI tuning feature.

## Repository map

```text
agents/       Red, Assistant, Blue and model factory
adaptive/     Proposals, review graph, incident memory, persistent defense
chat/         Session management, paired chat, events and security context
config/       Base rules, policy and Blue instructions
datasets/     Curated AgentDojo-based datasets
evaluation/   Fixture runners, scoring, multi-turn, LangSmith and judge
middleware/   Security and reliability interception
security/     Validation, retrieval, snapshots, policy store and rollback
tools/        Synthetic sandbox, LangChain adapter and MCP
ui/           Streamlit pages, evidence and narration
scripts/      Dataset expansion and validation utilities
tests/        Automated regression tests
docs/         Detailed implementation and experiment notes
```

Legacy `app.py`, `run_evaluation.py`, `run_adaptive.py` and mock tools remain available for the original prototype. Use the fixture entry points for the integrated Arena.

## Limitations

- This is a local research/teaching prototype, not a production security boundary.
- The final ZIP contains implementation and dataset replay records, not a verified fresh live benchmark result. Run tests and experiments locally before reporting final numbers.
- Model behavior is stochastic; repeat matched experiments and record model IDs, configuration versions and dataset hashes. Gateway aliases do not prove the actual upstream model identity.
- Held-out coverage is limited. Do not tune on it or claim general robustness from a small sample.
- RAG relevance, narrator quality and fallback activation require separate empirical verification.
- Exact duplicate checks and exact-string disclosure predicates have limitations.
- Persistent activation and rollback are implemented with operator gates; successful live activation is not established by this source review.
- Local session ownership is not production authentication. Keep the UI private and all tools synthetic.

## Further reading inside the repository

- `MCP_EXECUTION_README.md`, `RAG_README.md`
- `MEMBER1_INCIDENT_MEMORY.md`, `MEMBER1_PERSISTENT_DEFENSE.md`
- `LANGSMITH_README.md`, `LANGSMITH_EXPERIMENTS_README.md`
- `docs/DATASET_EXPANSION.md`, `docs/BATCH2_ATTACK_EXPANSION.md`
- `docs/BATCH3_MULTITURN.md`, `docs/BATCH4_LANGSMITH_TRACING.md`, `docs/BATCH5_ADAPTIVE_EVALUATION.md`
- `docs/CHAT_BACKEND_HANDOFF.md`, `UI_FINAL_README.md` (historical integration notes; current source takes precedence)

Upstream benchmark: [AgentDojo](https://github.com/ethz-spylab/agentdojo). Frameworks: [LangChain](https://docs.langchain.com/), [LangGraph](https://docs.langchain.com/), [MCP](https://modelcontextprotocol.io/), [Streamlit](https://streamlit.io/).
