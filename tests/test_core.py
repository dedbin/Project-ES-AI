import pytest

from es.core import normalize_terms, verify_triple


@pytest.mark.parametrize(
    ("n", "terms"),
    [
        (5, (2, 5, 10)),
        (4, (2, 3, 6)),
        (3, (1, 4, 12)),
    ],
)
def test_verify_triple_accepts_known_solutions(n: int, terms: tuple[int, int, int]) -> None:
    assert verify_triple(n, terms)


@pytest.mark.parametrize(
    ("n", "terms"),
    [
        (5, (2, 2, 10)),
        (5, (0, 5, 10)),
        (5, (2, 5, 11)),
        (2, (1, 2, 3)),
    ],
)
def test_verify_triple_rejects_invalid_inputs(n: int, terms: tuple[int, int, int]) -> None:
    assert not verify_triple(n, terms)


def test_normalize_terms_sorts_unordered_certificate_terms() -> None:
    assert normalize_terms((5, 2, 10)) == (2, 5, 10)


def test_normalize_terms_rejects_wrong_count() -> None:
    with pytest.raises(ValueError):
        normalize_terms((1, 2))
