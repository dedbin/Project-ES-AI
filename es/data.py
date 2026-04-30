"""Dataset generation for small exact Erdős-Straus solutions."""

from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path

from sympy import isprime

from es.core import verify_triple
from es.solver import solve_n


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
