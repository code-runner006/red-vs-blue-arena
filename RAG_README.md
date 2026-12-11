# Local policy retrieval

Blue ranks approved statements from the active security policy using IDF-weighted lexical overlap and an action-type boost. It retrieves up to four excerpts and appends them to the Blue system message. The full policy remains mandatory. This is lightweight lexical retrieval-augmented generation, not embedding/vector RAG. No new dependencies or external index are needed.

The corpus is the current policy snapshot (including approved candidate changes when a candidate snapshot is benchmarked). User text can influence ranking only. Tool results, raw arguments and evaluation labels are excluded from the query. No fixture data is added to the trusted corpus. Retrieval errors propagate to the existing fail-closed middleware.

Run `python -m pytest tests/test_policy_retrieval.py -v`, then `python -m pytest -q`. Run a development evaluation with `python run_fixture_evaluation.py --live --suite slack --transport mcp` if the MCP transport has already been verified locally. Direct transport remains available.

The policy is small and already loaded in full; retrieval duplicates selected statements to emphasize relevance, not reduce tokens. Improvement in accuracy or security has not been established. A matched RAG-on/off experiment would be needed to isolate its contribution. No automatic knowledge ingestion or activation of candidate policies is provided.
