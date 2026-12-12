# Batch 2: UI redesign

Extract into repository root on feature/ui-redesign. Replaces presentation files only. Existing UI action services, backend and model config unchanged.

- All seven pages redesigned with shared dark styling. Chat lifecycle preserved.
- Live chat events are actual metadata. Live Arena remains post-run evidence.
- Evaluation uses existing matched metrics. Paired benchmark remains direct-only.
- Adaptive candidate review remains in-memory. Persistent registry and incidents are read-only; activation/rollback UI deferred.
- No new dependencies beyond existing UI requirements.
- No new LangSmith uploads or held-out execution.

Verification: Python syntax compilation only; Streamlit and full local backend not available in build environment. Run `python -m pytest -q` and `python -m streamlit run ui/app.py`. Open every page, test chat, benchmark report selection and adaptive review.
