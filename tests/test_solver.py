from es.core import verify_triple
from es.solver import (
    _divisors_from_factorization,
    _divisors_of_square,
    solve_n,
    solve_n_with_limit,
)


def test_divisors_from_factorization_are_complete_and_sorted() -> None:
    assert _divisors_from_factorization({3: 1, 2: 2}) == (1, 2, 3, 4, 6, 12)


def test_divisors_of_square_are_complete_and_sorted() -> None:
    assert _divisors_of_square(6) == (1, 2, 3, 4, 6, 9, 12, 18, 36)


def test_solve_n_finds_verified_solution_for_3_to_100() -> None:
    for n in range(3, 101):
        solutions = solve_n(n)
        assert solutions, f"no solution found for n={n}"
        assert verify_triple(n, solutions[0])


def test_solve_n_5_returns_verified_solution() -> None:
    solutions = solve_n(5)
    assert solutions
    assert verify_triple(5, solutions[0])


def test_solve_n_with_limit_reports_truncation() -> None:
    result = solve_n_with_limit(11, max_solutions=1)

    assert len(result.solutions) == 1
    assert result.truncated is True
    assert verify_triple(11, result.solutions[0])
