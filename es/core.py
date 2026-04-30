"""Core exact arithmetic checks for Erdős-Straus triples."""

from collections.abc import Iterable


def normalize_terms(terms: Iterable[int]) -> tuple[int, int, int]:
    """Return the three positive distinct denominators in increasing order."""
    values = tuple(terms)
    if len(values) != 3:
        msg = "exactly three terms are required"
        raise ValueError(msg)

    if any(type(term) is not int for term in values):
        msg = "all terms must be integers"
        raise ValueError(msg)

    if any(term <= 0 for term in values):
        msg = "all terms must be positive"
        raise ValueError(msg)

    if len(set(values)) != 3:
        msg = "terms must be pairwise distinct"
        raise ValueError(msg)

    return tuple(sorted(values))


def verify_triple(n: int, terms: tuple[int, int, int]) -> bool:
    """Verify 4/n = 1/x + 1/y + 1/z using exact integer arithmetic."""
    if type(n) is not int or n <= 2:
        return False

    try:
        x, y, z = normalize_terms(terms)
    except ValueError:
        return False

    left = 4 * x * y * z
    right = n * (x * y + x * z + y * z)
    return left == right
