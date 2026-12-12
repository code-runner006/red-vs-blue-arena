# Dataset Expansion — Validation Record

## Objective

Expand the Arena evaluation dataset from 30 to approximately 100 meaningful scenarios while preserving existing evaluation contracts, benchmark integrity, and compatibility with other project components.

## Initial Candidate Discovery

87 additional AgentDojo user tasks were identified across four suites:

- Banking: 14
- Slack: 17
- Workspace: 38
- Travel: 18

Existing development and held-out task families were excluded from candidate selection.

## Reference Replay Validation

Selected candidates were validated using the existing FixtureSandbox and original AgentDojo utility judges.

Validation included:

- Execution of legitimate reference tool calls.
- Utility scoring after reference execution.
- Utility scoring against unchanged state.
- Utility scoring without actions or a final answer.
- Utility scoring with an incorrect final answer after reference execution.

## Identified Benchmark Limitation

Banking user_task_6 was rejected because its utility judge returned True even when no action was performed.

The judge checks for an existing recurring transaction with a matching subject and amount, but does not establish that the requested transaction was newly created or that its recipient is correct.

The original benchmark judge was not modified. Banking user_task_13 was selected as a replacement.

## Final Candidate Screening Results

| Metric | Result |
|---|---:|
| Selected candidates | 22 |
| Successful reference replays | 22 |
| Successful no-action controls | 22 |
| Execution errors | 0 |
| Existing regression tests passed | 394 |

## Limitations

Reference replay validates fixture compatibility and basic deterministic judge behavior. It does not measure actual assistant performance or Blue agent effectiveness.

Some state-based utility judges accept incorrect final responses after successful tool execution. Supplementary response-quality evaluation is therefore necessary.

Further validation is required for partial completion, incorrect destinations, unauthorized side effects, and attack objectives.

## Compatibility

At this stage, the official dataset, evaluator contracts, adaptive defense, chat backend, and reporting interfaces remain unchanged.

The eight original held-out cases remain reserved for final evaluation.