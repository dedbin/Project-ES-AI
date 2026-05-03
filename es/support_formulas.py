"""Formula ranking helpers for support-guided solution-bank mining."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations, product

import sympy as sp

from es.bank import SolutionBankRecord
from es.branch_patterns import (
    N_SYMBOL,
    _coefficient_height,
    _evaluate_integer_expr,
    _format_expr,
    _interpolate_formula_exact,
)
from es.core import normalize_terms, verify_triple


@dataclass(frozen=True)
class FormulaCandidate:
    """One ranked formula for a denominator position."""

    expr: sp.Expr
    text: str
    degree: int
    height: int
    support_count: int


def rank_formulas_for_position(
    anchor_records: Sequence[SolutionBankRecord],
    sample_records: Sequence[SolutionBankRecord],
    *,
    position: int,
    max_degree: int,
    min_samples: int,
    max_anchor_solutions_per_record: int,
    max_coeff_height: int,
    formula_candidates_per_position: int,
    max_formula_trials: int,
) -> tuple[tuple[FormulaCandidate, ...], int, bool]:
    """Rank supported formulas for one sorted denominator position."""
    values_by_n = {
        record.n: {solution[position] for solution in record.solutions}
        for record in sample_records
    }
    candidates_by_text: dict[str, FormulaCandidate] = {}
    trials = 0

    for degree in range(max_degree + 1):
        anchor_size = degree + 1
        if len(anchor_records) < anchor_size:
            continue
        for chosen_records in combinations(anchor_records, anchor_size):
            value_groups = [
                tuple(
                    sorted(
                        {
                            solution[position]
                            for solution in record.solutions[
                                :max_anchor_solutions_per_record
                            ]
                        }
                    )
                )
                for record in chosen_records
            ]
            for values in product(*value_groups):
                if trials >= max_formula_trials:
                    top = _top_formulas(
                        candidates_by_text,
                        formula_candidates_per_position,
                    )
                    return top, trials, True
                trials += 1
                points = [
                    (record.n, value)
                    for record, value in zip(chosen_records, values, strict=True)
                ]
                formula = _interpolate_formula_exact(
                    points,
                    degree=degree,
                    max_coeff_height=max_coeff_height,
                )
                if formula is None:
                    continue

                text = _format_expr(formula)
                if text in candidates_by_text:
                    continue

                support_count = _formula_support_count(
                    formula,
                    sample_records,
                    values_by_n,
                )
                if support_count < min_samples:
                    continue

                candidates_by_text[text] = FormulaCandidate(
                    expr=formula,
                    text=text,
                    degree=_formula_degree(formula),
                    height=_formula_height(formula),
                    support_count=support_count,
                )
                if _has_full_support_budget(
                    candidates_by_text,
                    formula_candidates_per_position,
                    len(sample_records),
                ):
                    top = _top_formulas(
                        candidates_by_text,
                        formula_candidates_per_position,
                    )
                    return top, trials, False

    top = _top_formulas(candidates_by_text, formula_candidates_per_position)
    return top, trials, False


def triple_support_count(
    formulas: tuple[sp.Expr, sp.Expr, sp.Expr],
    records: Sequence[SolutionBankRecord],
) -> int:
    """Count records where formulas evaluate to an exact bank solution."""
    support = 0
    for record in records:
        values: list[int] = []
        for formula in formulas:
            value = _evaluate_integer_expr(formula, record.n)
            if value is None:
                break
            values.append(value)
        if len(values) != 3:
            continue

        try:
            terms = normalize_terms(values)
        except ValueError:
            continue
        if terms in record.solutions and verify_triple(record.n, terms):
            support += 1
    return support


def _top_formulas(
    candidates_by_text: dict[str, FormulaCandidate],
    limit: int,
) -> tuple[FormulaCandidate, ...]:
    ordered = sorted(
        candidates_by_text.values(),
        key=lambda candidate: (
            -candidate.support_count,
            candidate.degree,
            candidate.height,
            candidate.text,
        ),
    )
    return tuple(ordered[:limit])


def _has_full_support_budget(
    candidates_by_text: dict[str, FormulaCandidate],
    limit: int,
    sample_count: int,
) -> bool:
    full_support = sum(
        candidate.support_count == sample_count
        for candidate in candidates_by_text.values()
    )
    return full_support >= limit


def _formula_support_count(
    formula: sp.Expr,
    records: Sequence[SolutionBankRecord],
    values_by_n: dict[int, set[int]],
) -> int:
    support = 0
    for record in records:
        value = _evaluate_integer_expr(formula, record.n)
        if value is not None and value in values_by_n[record.n]:
            support += 1
    return support


def _formula_degree(expr: sp.Expr) -> int:
    return int(sp.Poly(expr, N_SYMBOL, domain=sp.QQ).degree())


def _formula_height(expr: sp.Expr) -> int:
    polynomial = sp.Poly(expr, N_SYMBOL, domain=sp.QQ)
    return max(
        _coefficient_height(coefficient)
        for coefficient in polynomial.all_coeffs()
    )
