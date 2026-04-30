"""Loading and symbolic verification for parametric certificates."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import sympy as sp
from sympy.core.sympify import SympifyError


@dataclass(frozen=True)
class Certificate:
    """A parametric certificate over one or more residue classes."""

    name: str
    modulus: int
    residues: tuple[int, ...]
    min_n: int
    terms: tuple[str, str, str]
    description: str = ""


@dataclass(frozen=True)
class CertificateReport:
    """Result of symbolic certificate verification."""

    name: str
    status: str
    accepted: bool
    reasons: tuple[str, ...]
    checked_residues: tuple[int, ...]


def load_certificates(path: str) -> list[Certificate]:
    """Load certificate records from a JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    certificates: list[Certificate] = []

    for item in raw.get("certificates", []):
        certificates.append(
            Certificate(
                name=str(item["name"]),
                modulus=int(item["modulus"]),
                residues=tuple(int(residue) for residue in item["residues"]),
                min_n=int(item["min_n"]),
                terms=tuple(str(term) for term in item["terms"]),  # type: ignore[arg-type]
                description=str(item.get("description", "")),
            )
        )

    return certificates


def verify_certificate(cert: Certificate) -> CertificateReport:
    """Symbolically verify a certificate using conservative exact checks."""
    reasons: list[str] = []

    if cert.modulus <= 0:
        return _rejected(cert, ["modulus must be positive"])

    if cert.min_n <= 2:
        reasons.append("min_n must be greater than 2")

    if not cert.residues:
        return _rejected(cert, ["at least one residue is required"])

    if len(cert.terms) != 3:
        return _rejected(cert, ["exactly three terms are required"])

    if any(residue < 0 or residue >= cert.modulus for residue in cert.residues):
        return _rejected(cert, ["residues must satisfy 0 <= residue < modulus"])

    n_symbol = sp.Symbol("n", integer=True)
    k_symbol = sp.Symbol("k", integer=True)
    try:
        parsed_terms = [_parse_term(term, n_symbol) for term in cert.terms]
    except (SympifyError, SyntaxError, TypeError) as exc:
        return _rejected(cert, [f"failed to parse term: {exc}"])

    for residue in cert.residues:
        residue_reasons = _verify_residue(
            cert=cert,
            residue=residue,
            n_symbol=n_symbol,
            k_symbol=k_symbol,
            parsed_terms=parsed_terms,
        )
        reasons.extend(residue_reasons)

    if reasons:
        return _rejected(cert, reasons)

    return CertificateReport(
        name=cert.name,
        status="accepted",
        accepted=True,
        reasons=(),
        checked_residues=cert.residues,
    )


def _verify_residue(
    cert: Certificate,
    residue: int,
    n_symbol: sp.Symbol,
    k_symbol: sp.Symbol,
    parsed_terms: list[sp.Expr],
) -> list[str]:
    n_substitution = cert.modulus * k_symbol + residue
    k0 = _ceil_div(cert.min_n - residue, cert.modulus)
    reasons: list[str] = []
    polynomial_terms: list[sp.Expr] = []

    for index, term in enumerate(parsed_terms, start=1):
        denominator = _denominator(term)
        denominator_substituted = sp.expand(denominator.subs(n_symbol, n_substitution))
        if not _prove_nonzero(denominator_substituted, k_symbol, k0):
            reasons.append(
                f"residue {residue}: term {index} denominator was not proved nonzero"
            )
            continue

        substituted = sp.cancel(sp.simplify(term.subs(n_symbol, n_substitution)))
        polynomial = _integer_polynomial(substituted, k_symbol)
        if polynomial is None:
            reasons.append(f"residue {residue}: term {index} is not an integer polynomial")
            continue
        polynomial_terms.append(polynomial)

        if not _prove_positive(polynomial, k_symbol, k0):
            reasons.append(f"residue {residue}: term {index} positivity was not proved")

    if len(polynomial_terms) != 3:
        return reasons

    for left_index in range(3):
        for right_index in range(left_index + 1, 3):
            diff = sp.expand(polynomial_terms[left_index] - polynomial_terms[right_index])
            reverse_diff = -diff
            if not (
                _prove_positive(diff, k_symbol, k0)
                or _prove_positive(reverse_diff, k_symbol, k0)
            ):
                reasons.append(
                    f"residue {residue}: terms {left_index + 1} and {right_index + 1} "
                    "were not proved distinct"
                )

    identity = sp.simplify(
        sum(sp.Integer(1) / term for term in polynomial_terms)
        - sp.Integer(4) / n_substitution
    )
    if identity != 0:
        reasons.append(f"residue {residue}: identity is not symbolically exact")

    return reasons


def _parse_term(term: str, n_symbol: sp.Symbol) -> sp.Expr:
    return sp.sympify(term, locals={"n": n_symbol}, evaluate=False)


def _denominator(expr: sp.Expr) -> sp.Expr:
    _numerator, denominator = expr.as_numer_denom()
    return sp.factor(denominator)


def _integer_polynomial(expr: sp.Expr, symbol: sp.Symbol) -> sp.Expr | None:
    if not expr.is_polynomial(symbol):
        return None

    try:
        polynomial = sp.Poly(sp.expand(expr), symbol, domain=sp.QQ)
    except sp.polys.polyerrors.PolynomialError:
        return None

    if any(not coefficient.is_Rational or coefficient.q != 1 for coefficient in polynomial.all_coeffs()):
        return None

    return sp.expand(polynomial.as_expr())


def _prove_positive(expr: sp.Expr, symbol: sp.Symbol, lower_bound: int) -> bool:
    h_symbol = sp.Symbol("h", integer=True, nonnegative=True)
    shifted = sp.expand(expr.subs(symbol, lower_bound + h_symbol))

    if not shifted.is_polynomial(h_symbol):
        return False

    try:
        polynomial = sp.Poly(shifted, h_symbol, domain=sp.QQ)
    except sp.polys.polyerrors.PolynomialError:
        return False

    coefficients = polynomial.all_coeffs()
    constant = polynomial.eval(0)
    return all(coefficient >= 0 for coefficient in coefficients) and constant > 0


def _prove_nonzero(expr: sp.Expr, symbol: sp.Symbol, lower_bound: int) -> bool:
    expanded = sp.expand(expr)
    return _prove_positive(expanded, symbol, lower_bound) or _prove_positive(
        -expanded,
        symbol,
        lower_bound,
    )


def _ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def _rejected(cert: Certificate, reasons: list[str]) -> CertificateReport:
    return CertificateReport(
        name=cert.name,
        status="rejected",
        accepted=False,
        reasons=tuple(reasons),
        checked_residues=cert.residues,
    )
