# AGENTS.md

## Project

This repository is a research workbench for AI-assisted exploration of the Erdos-Straus problem:

```text
4/n = 1/x + 1/y + 1/z
```

with positive distinct integer denominators.

## Hard Rules

1. Do not claim that the Erdos-Straus conjecture is solved.
2. Do not use floating point arithmetic for mathematical checks.
3. Use exact integer, rational, or symbolic arithmetic only.
4. Every returned triple must be verified by exact arithmetic.
5. Never mark a conjecture or certificate as proven without symbolic verification.
6. Certificate terms may be unordered; normalize triples for output.
7. For certificates, prove positivity and pairwise distinctness symbolically.
8. Do not accept empirical evidence as proof.
9. Prefer small, auditable functions over clever code.
10. Every new mathematical rule needs tests.
11. Keep milestone 1 limited; do not implement LLM subagents in code.

## Coding Conventions

- Python 3.11+.
- Use pytest.
- Use sympy for symbolic algebra and factorization.
- Keep modules small:
  - `core.py`: exact arithmetic and triple validation
  - `solver.py`: deterministic solver
  - `certs.py`: certificate loading and symbolic verification
  - `coverage.py`: residue coverage
  - `data.py`: dataset generation
  - `cli.py`: command line interface

## Certificate Policy

A certificate can be marked accepted only if all of the following are proven:

- terms are integer-valued on the claimed residue classes;
- terms are positive for all `n >= min_n` in each class;
- terms are pairwise distinct;
- the identity is symbolically exact.

If any condition is not proven, mark the certificate as rejected or needs_review.

## Research Policy

Empirical search is allowed for generating hypotheses.
Empirical search is not proof.
