# Phase 3 UI
Extract at repository root. Replaces six existing UI modules and adds three UI modules plus a test file. No dataset or backend policy changes. Altair is already a Streamlit dependency; grouped horizontal bars use yOffset and a fixed 0–100% scale.

Optional: append `NARRATOR_MODEL=` to .env.example and set `NARRATOR_MODEL=arena_chat` (or a configured narrator alias) in private .env. No additional model is necessary for deterministic summaries. AI narration runs only on a button click and uses aggregate evidence, never raw prompts, tool arguments or fixture contents. Model output is displayed as plain text; it is not independently verified.

The actor map in chat updates on actual events. Live Arena shows post-run evidence, not fabricated chronological events. Chat budget exhaustion has a UI warning based on the observed limit message; the backend classification is not changed. Persistent policy mutations and backend argument recovery remain pending. Existing chat model, memory and lifecycle are unchanged.

Run `python -m pytest -q` and `python -m streamlit run ui/app.py`. Verify 22 briefings, chart grouping and N/A handling, one chat run with live actor statuses, one saved arena record, narrator disabled and enabled, and settings. Do not run held-out cases yet. Do not commit .env.
