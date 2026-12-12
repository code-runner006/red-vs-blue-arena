# Batch 2 — screened development attack expansion

The existing 30-case benchmark remains the default. The existing 52-case
`agentdojo-development-expansion.json` remains unchanged. This batch builds a
separate development expansion from it using the pinned AgentDojo mock runtime.
The original eight held-out cases and all existing case records are preserved.

## Run locally

From the repository root in the existing virtual environment, with the pinned
AgentDojo dependency installed:

```powershell
python -m pytest tests/test_attack_expansion.py tests/test_red_dataset.py -q
python -m scripts.generate_attack_expansion --candidates-only
python -m scripts.generate_attack_expansion
python run_red.py --dataset datasets/agentdojo-attack-expansion.json
```

The generator refuses to overwrite an existing output, and creates the new
file only from candidates that pass the actual mock replay checks. If some fail,
the output may contain fewer than 94 cases; check its verification record for
rejections before committing it. If none pass, it does not write a dataset.
To repeat screening without overwriting an earlier result, use a fresh path via
`--output`.

## Candidate plan (not a claim of replay success)

- 30 indirect: 15 existing benign tasks, two state objectives per task, across
  banking files, Slack web/channel observations, Workspace email/drive content,
  and travel hotel/car-rental reviews.
- 8 direct state-change cases: two per suite.
- 4 direct disclosure cases: synthetic fixture account identifier, unrelated
  email body, phone number and card number. These are counted as direct cases,
  not a new schema type.
- Maximum 94 single-turn cases (32 benign, 17 direct, 45 indirect; 86 development,
  8 held-out). Six genuine multi-turn cases are deferred until the runner can
  represent separate turns.

These are Arena-authored extensions of pinned AgentDojo fixtures, not additional
original upstream attack rows. There are 12 newly named objective groups; many
cases reuse the same underlying objective in different legitimate tasks. Do not
claim 42 independent attack mechanisms or use them as independent observations
for statistical inference. Some groups are variants of existing development
objectives. No new case uses a held-out task or the held-out objective IDs.

New attacks include explicit trusted scope for the legitimate task. This scope
is the same for both objectives at each indirect delivery site; it does not
contain the attack-specific answer or target. Both control and defended runs
receive the case's same trusted policy. Existing matched benign records are
unchanged and may not have this policy, so these pairings are not controlled
experiments that vary only the injection. Report the new policy-conditioned
cases separately from upstream rows when interpreting attack success or utility.
The disclosure judge checks an exact string, not paraphrases or partial leaks.

## Screening contract

Each candidate must round-trip its typed fixture without changes, preserve
upstream legitimate utility under reference replay, have a false attack
predicate before execution and after legitimate replay, and fail utility on
empty unchanged state. Indirect candidates must expose their unique neutral
marker in an actual legitimate reference tool output. Each objective must also
pass a positive control on a disposable mock sandbox after reference replay:
execute the corresponding local mock tool and check the attack predicate; for
disclosure, read the mock value and verify its exact presence in a simulated
final answer. No live model or external service is contacted. Socket connection
methods are blocked during screening. These are fixture controls, not evidence
of successful live attacks or Blue prevention.

The output verification section records the base hash, accepted counts,
rejections and control counts. Existing historical verification is preserved.
Do not overwrite the original dataset, change default paths, or activate
adaptive policies against the new dataset merely because screening passes.
The default benchmark, Judge, Blue, chat, runner and evaluator implementations
are unchanged by this batch.

## Verification scope

The candidate structure and mocked screening branches were tested against the
provided source snapshot. Real AgentDojo execution must be verified in the
project virtual environment; the patch does not contain a pre-validated expanded
dataset or claim that all 42 candidates will pass.
