"""Deterministic divisor-based solver for small Erdős-Straus instances."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from sympy import factorint

from es.core import normalize_terms, verify_triple


@dataclass(frozen=True)
class SolveResult:
    """Bounded solver output with an explicit early-stop flag."""

    solutions: tuple[tuple[int, int, int], ...]
    truncated: bool


def _divisors_from_factorization(factors: Mapping[int, int]) -> tuple[int, ...]:
    """Return all positive divisors from a prime factorization."""
    divisors: tuple[int, ...] = (1,)
    for prime in sorted(factors):
        exponent = factors[prime]
        if prime <= 1 or exponent < 0:
            msg = "factorization must contain positive primes and exponents"
            raise ValueError(msg)

        next_divisors: list[int] = []
        power = 1
        for _ in range(exponent + 1):
            next_divisors.extend(divisor * power for divisor in divisors)
            power *= prime
        divisors = tuple(next_divisors)

    return tuple(sorted(divisors))


def _square_factorization(value: int) -> dict[int, int]:
    """Return the prime factorization of value squared."""
    if type(value) is not int or value <= 0:
        msg = "value must be a positive integer"
        raise ValueError(msg)

    return {int(prime): int(exponent) * 2 for prime, exponent in factorint(value).items()}


@lru_cache(maxsize=65_536)
def _divisors_of_square(value: int) -> tuple[int, ...]:
    """Return positive divisors of value squared in increasing order."""
    return _divisors_from_factorization(_square_factorization(value))


def solve_n_with_limit(n: int, max_solutions: int = 1) -> SolveResult:
    """Find verified triples and report whether the search stopped at the cap."""
    if type(n) is not int or n <= 2 or max_solutions <= 0:
        return SolveResult(solutions=(), truncated=False)

    solutions: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()

    min_x = n // 4 + 1
    max_x = (3 * n) // 4

    for x in range(min_x, max_x + 1):
        a = 4 * x - n
        b = n * x
        if a <= 0:
            continue

        b_squared = b * b
        for divisor in _divisors_of_square(b):
            # Larger divisors mirror an earlier y/z pair after normalization.
            if divisor > b:
                break

            numerator_y = b + divisor
            numerator_z = b + b_squared // divisor

            if numerator_y % a != 0 or numerator_z % a != 0:
                continue

            y = numerator_y // a
            z = numerator_z // a

            try:
                terms = normalize_terms((x, y, z))
            except ValueError:
                continue

            if terms in seen or not verify_triple(n, terms):
                continue

            seen.add(terms)
            solutions.append(terms)
            if len(solutions) >= max_solutions:
                return SolveResult(solutions=tuple(solutions), truncated=True)

    return SolveResult(solutions=tuple(solutions), truncated=False)


def solve_n(n: int, max_solutions: int = 1) -> list[tuple[int, int, int]]:
    """Find verified triples for one small n by the classical divisor reduction."""
    return list(solve_n_with_limit(n, max_solutions=max_solutions).solutions)
