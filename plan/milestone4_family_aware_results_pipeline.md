# Task Plan: Milestone 4 Family-Aware Results Pipeline

## Goal
Turn raw modulo-840 novelty candidates into a compact, verified certificate bank of unique reduced families plus review artifacts and next-search frontier.

## Phases
- [x] Phase 1: Inspect existing certificate, coverage, novelty-search, and CLI patterns.
- [x] Phase 2: Design family reduction, dedup ranking, and output schema that fits current code.
- [x] Phase 3: Implement curation pipeline, CLI command, and family-aware novelty-search mode.
- [x] Phase 4: Add targeted unit and CLI regression tests.
- [x] Phase 5: Run verification and summarize status.

## Key Questions
1. How are current certificate JSON entries represented and verified?
2. How does novelty-search store accepted/raw audit results?
3. Which coverage helpers already compute residue sets modulo 840?

## Decisions Made
- Keep `min_n` conservative from the source candidate during reduction.
- Avoid runtime LLM/subagent code; all logic stays deterministic and exact.
- Implement curation in a new deterministic module instead of mixing report
  rendering into the verifier.
- Preserve existing `novelty-search` behavior unless `--family-aware` is set.

## Errors Encountered
- `python` launcher is unavailable in the sandbox, and default `uv` cache is
  outside the workspace. Resolved by running `uv` with `UV_CACHE_DIR` inside
  `temp/uv-cache`.

## Status
**Completed** - curation outputs were generated and verified with pytest plus
`check-certs`.
