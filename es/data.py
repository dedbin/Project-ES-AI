"""Dataset generation for small exact Erdős-Straus solutions."""

from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path

from sympy import isprime

from es.core import normalize_terms, verify_triple
from es.solver import solve_n, solve_n_with_limit


def _candidate_ns(limit: int, primes_only: bool) -> Iterator[tuple[int, bool]]:
    """Yield n values with their primality flag."""
    for n in range(3, limit + 1):
        is_prime = bool(isprime(n))
        if primes_only and not is_prime:
            continue
        yield n, is_prime


def _solution_record(n: int, is_prime: bool) -> dict[str, object]:
    """Build one internally checked JSON-serializable solution record."""
    solutions = solve_n(n, max_solutions=1)
    terms = solutions[0] if solutions else None
    checked = False

    if terms is not None:
        checked = verify_triple(n, terms)
        if not checked:
            msg = f"solver returned an invalid triple for n={n}"
            raise ValueError(msg)

    return {
        "n": n,
        "terms": list(terms) if terms is not None else None,
        "method": "divisor_solver",
        "checked": checked,
        "n_mod_3": n % 3,
        "n_mod_6": n % 6,
        "n_mod_840": n % 840,
        "is_prime": is_prime,
    }


def _solution_bank_record(
    n: int,
    is_prime: bool,
    *,
    max_solutions: int,
) -> dict[str, object]:
    """Build one checked multi-solution bank record."""
    solve_result = solve_n_with_limit(n, max_solutions=max_solutions)
    normalized_solutions: set[tuple[int, int, int]] = set()

    for terms in solve_result.solutions:
        normalized = normalize_terms(terms)
        if not verify_triple(n, normalized):
            msg = f"solver returned an invalid triple for n={n}"
            raise ValueError(msg)
        normalized_solutions.add(normalized)

    solutions = tuple(sorted(normalized_solutions))
    checked = bool(solutions)

    return {
        "n": n,
        "solutions": [list(terms) for terms in solutions],
        "solution_count": len(solutions),
        "solver_cap": max_solutions,
        "truncated": solve_result.truncated,
        "method": "divisor_solver",
        "checked": checked,
        "n_mod_3": n % 3,
        "n_mod_6": n % 6,
        "n_mod_840": n % 840,
        "is_prime": is_prime,
    }


def generate_solutions(limit: int, out_path: str | Path, primes_only: bool = False) -> None:
    """Generate JSONL solution records for 3 <= n <= limit."""
    if type(limit) is not int:
        msg = "limit must be an integer"
        raise TypeError(msg)

    output_path = Path(out_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as handle:
        for n, is_prime in _candidate_ns(limit, primes_only):
            record = _solution_record(n, is_prime)
            line = json.dumps(record, sort_keys=True, allow_nan=False)
            handle.write(f"{line}\n")


def generate_solution_bank(
    limit: int,
    out_path: str | Path,
    *,
    max_solutions: int = 100,
    primes_only: bool = False,
) -> None:
    """Generate JSONL records with multiple verified solutions per n."""
    if type(limit) is not int:
        msg = "limit must be an integer"
        raise TypeError(msg)
    if type(max_solutions) is not int or max_solutions <= 0:
        msg = "max_solutions must be a positive integer"
        raise ValueError(msg)

    output_path = Path(out_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as handle:
        for n, is_prime in _candidate_ns(limit, primes_only):
            record = _solution_bank_record(
                n,
                is_prime,
                max_solutions=max_solutions,
            )
            line = json.dumps(record, sort_keys=True, allow_nan=False)
            handle.write(f"{line}\n")
