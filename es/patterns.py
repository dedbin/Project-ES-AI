"""Deterministic pattern mining for exact Erdos-Straus solution records."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import Path

import sympy as sp

from es.candidates import CandidateReport
from es.certs import Certificate, verify_certificate
from es.core import normalize_terms, verify_triple


DEFAULT_MAX_DEGREE = 2
DEFAULT_MAX_COEFF_HEIGHT = 10_000
DEFAULT_MIN_SAMPLES = 5
MAX_REPORTED_SAMPLES = 20

N_SYMBOL = sp.Symbol("n")


@dataclass(frozen=True)
class SolutionRecord:
    """One JSONL solution record, revalidated before use."""

    n: int
    terms: tuple[int, int, int] | None
    checked: bool
    is_prime: bool | None = None


def load_solution_records(path: str | Path) -> list[SolutionRecord]:
    """Load JSONL solution records and re-verify all provided triples."""
    records: list[SolutionRecord] = []
    input_path = Path(path)

    with input_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                msg = f"{input_path}:{line_number}: invalid JSON: {exc.msg}"
                raise ValueError(msg) from exc

            records.append(_parse_solution_record(raw, input_path, line_number))

    return records


def filter_records(
    records: Iterable[SolutionRecord],
    *,
    checked_only: bool = True,
    primes_only: bool = False,
    residue_modulus: int | None = None,
    residue: int | None = None,
) -> list[SolutionRecord]:
    """Filter records by checked status, primality, and optional residue."""
    if (residue_modulus is None) != (residue is None):
        msg = "residue_modulus and residue must be provided together"
        raise ValueError(msg)

    if residue_modulus is not None:
        _validate_modulus_and_residue(residue_modulus, residue)

    selected: list[SolutionRecord] = []
    for record in records:
        if checked_only and (not record.checked or record.terms is None):
            continue
        if primes_only and record.is_prime is not True:
            continue
        if residue_modulus is not None and record.n % residue_modulus != residue:
            continue
        selected.append(record)

    return selected


def group_by_residue(
    records: Iterable[SolutionRecord],
    modulus: int,
) -> dict[int, list[SolutionRecord]]:
    """Group records into complete residue classes modulo ``modulus``."""
    if type(modulus) is not int or modulus <= 0:
        msg = "modulus must be a positive integer"
        raise ValueError(msg)

    groups: dict[int, list[SolutionRecord]] = {residue: [] for residue in range(modulus)}
    for record in records:
        groups[record.n % modulus].append(record)
    return groups


def fit_polynomial_formula(
    points: list[tuple[int, int]],
    max_degree: int = DEFAULT_MAX_DEGREE,
    *,
    max_coeff_height: int = DEFAULT_MAX_COEFF_HEIGHT,
) -> sp.Expr | None:
    """Fit a low-degree polynomial in ``n`` using exact interpolation."""
    if type(max_degree) is not int or max_degree < 0:
        msg = "max_degree must be a nonnegative integer"
        raise ValueError(msg)
    if type(max_coeff_height) is not int or max_coeff_height <= 0:
        msg = "max_coeff_height must be a positive integer"
        raise ValueError(msg)

    unique_points = _unique_integer_points(points)
    min_required = max(3, max_degree + 1)
    if len(unique_points) < min_required:
        return None

    interpolation_points = [
        (sp.Integer(x_value), sp.Integer(y_value)) for x_value, y_value in unique_points
    ]
    expr = sp.expand(sp.interpolate(interpolation_points, N_SYMBOL))

    try:
        polynomial = sp.Poly(expr, N_SYMBOL, domain=sp.QQ)
    except sp.polys.polyerrors.PolynomialError:
        return None

    if polynomial.degree() > max_degree:
        return None

    if any(
        _coefficient_height(coefficient) > max_coeff_height
        for coefficient in polynomial.all_coeffs()
    ):
        return None

    for x_value, y_value in unique_points:
        if sp.simplify(expr.subs(N_SYMBOL, x_value) - y_value) != 0:
            return None

    return sp.expand(polynomial.as_expr())


def mine_candidate_for_residue(
    records: list[SolutionRecord],
    *,
    modulus: int,
    residue: int,
    max_degree: int = DEFAULT_MAX_DEGREE,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    max_coeff_height: int = DEFAULT_MAX_COEFF_HEIGHT,
) -> CandidateReport | None:
    """Mine one polynomial candidate for a residue and verify it symbolically."""
    _validate_modulus_and_residue(modulus, residue)
    if type(min_samples) is not int or min_samples <= 0:
        msg = "min_samples must be a positive integer"
        raise ValueError(msg)

    checked = filter_records(
        records,
        checked_only=True,
        residue_modulus=modulus,
        residue=residue,
    )
    checked = sorted(checked, key=lambda record: record.n)
    if not checked:
        return None

    samples = tuple(record.n for record in checked[:MAX_REPORTED_SAMPLES])
    sample_count = len(checked)
    min_n = checked[0].n
    name = f"candidate_mod_{modulus}_residue_{residue}_deg_{max_degree}"

    if sample_count < min_samples:
        return CandidateReport(
            name=name,
            modulus=modulus,
            residues=(residue,),
            min_n=min_n,
            terms=(),
            status="needs_review",
            verification_status="needs_review",
            verification_reasons=(
                f"need at least {min_samples} checked samples; got {sample_count}",
            ),
            sample_count=sample_count,
            samples=samples,
        )

    sorted_terms = [normalize_terms(record.terms) for record in checked if record.terms]
    formulas: list[sp.Expr] = []
    diagnostics: list[str] = []
    for position in range(3):
        points = [
            (record.n, terms[position])
            for record, terms in zip(checked, sorted_terms, strict=True)
        ]
        formula = fit_polynomial_formula(
            points,
            max_degree=max_degree,
            max_coeff_height=max_coeff_height,
        )
        if formula is None:
            diagnostics.append(
                f"position {position}: no degree <= {max_degree} formula "
                "with conservative coefficient height"
            )
            return CandidateReport(
                name=name,
                modulus=modulus,
                residues=(residue,),
                min_n=min_n,
                terms=(),
                status="needs_review",
                verification_status="needs_review",
                verification_reasons=tuple(diagnostics),
                sample_count=sample_count,
                samples=samples,
                diagnostics=tuple(diagnostics),
            )
        formulas.append(formula)

    term_strings = tuple(_format_expr(formula) for formula in formulas)
    certificate = Certificate(
        name=name,
        modulus=modulus,
        residues=(residue,),
        min_n=min_n,
        terms=term_strings,
        description="Mined deterministic polynomial candidate.",
    )
    verification = verify_certificate(certificate)
    if verification.accepted:
        return CandidateReport(
            name=name,
            modulus=modulus,
            residues=(residue,),
            min_n=min_n,
            terms=term_strings,
            status="accepted",
            verification_status="accepted",
            verification_reasons=("passed symbolic certificate verification",),
            sample_count=sample_count,
            samples=samples,
        )

    return CandidateReport(
        name=name,
        modulus=modulus,
        residues=(residue,),
        min_n=min_n,
        terms=term_strings,
        status="rejected",
        verification_status=verification.status,
        verification_reasons=verification.reasons,
        sample_count=sample_count,
        samples=samples,
    )


def _parse_solution_record(
    raw: object,
    input_path: Path,
    line_number: int,
) -> SolutionRecord:
    if not isinstance(raw, dict):
        msg = f"{input_path}:{line_number}: record must be a JSON object"
        raise ValueError(msg)

    missing = {"n", "terms", "checked"} - set(raw)
    if missing:
        fields = ", ".join(sorted(missing))
        msg = f"{input_path}:{line_number}: missing required field(s): {fields}"
        raise ValueError(msg)

    n_value = raw["n"]
    if type(n_value) is not int or n_value <= 2:
        msg = f"{input_path}:{line_number}: n must be an integer greater than 2"
        raise ValueError(msg)

    checked_value = raw["checked"]
    if type(checked_value) is not bool:
        msg = f"{input_path}:{line_number}: checked must be a boolean"
        raise ValueError(msg)

    is_prime = _optional_bool(raw.get("is_prime"), input_path, line_number)
    terms = _parse_terms(raw["terms"], input_path, line_number)
    if terms is None and checked_value:
        msg = f"{input_path}:{line_number}: checked records must include terms"
        raise ValueError(msg)

    if terms is not None and not verify_triple(n_value, terms):
        msg = f"{input_path}:{line_number}: terms do not verify for n={n_value}"
        raise ValueError(msg)

    return SolutionRecord(
        n=n_value,
        terms=terms,
        checked=checked_value,
        is_prime=is_prime,
    )


def _parse_terms(
    raw_terms: object,
    input_path: Path,
    line_number: int,
) -> tuple[int, int, int] | None:
    if raw_terms is None:
        return None
    if not isinstance(raw_terms, list | tuple):
        msg = f"{input_path}:{line_number}: terms must be a list of three integers or null"
        raise ValueError(msg)

    try:
        return normalize_terms(tuple(raw_terms))
    except ValueError as exc:
        msg = f"{input_path}:{line_number}: invalid terms: {exc}"
        raise ValueError(msg) from exc


def _optional_bool(value: object, input_path: Path, line_number: int) -> bool | None:
    if value is None:
        return None
    if type(value) is bool:
        return value
    msg = f"{input_path}:{line_number}: is_prime must be a boolean when present"
    raise ValueError(msg)


def _unique_integer_points(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    values_by_x: dict[int, int] = {}
    for x_value, y_value in points:
        if type(x_value) is not int or type(y_value) is not int:
            msg = "points must contain integer coordinates"
            raise ValueError(msg)
        existing = values_by_x.get(x_value)
        if existing is not None and existing != y_value:
            return []
        values_by_x[x_value] = y_value
    return sorted(values_by_x.items())


def _coefficient_height(coefficient: sp.Rational) -> int:
    rational = sp.Rational(coefficient)
    return max(abs(int(rational.p)), int(rational.q))


def _format_expr(expr: sp.Expr) -> str:
    return sp.sstr(sp.factor(expr))


def _validate_modulus_and_residue(modulus: int, residue: int | None) -> None:
    if type(modulus) is not int or modulus <= 0:
        msg = "modulus must be a positive integer"
        raise ValueError(msg)
    if type(residue) is not int or residue < 0 or residue >= modulus:
        msg = "residue must satisfy 0 <= residue < modulus"
        raise ValueError(msg)
