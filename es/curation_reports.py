"""Markdown, LaTeX, and JSON payloads for curated certificate families."""

from __future__ import annotations

from collections.abc import Sequence

import sympy as sp
from sympy.core.sympify import SympifyError

from es.certs import Certificate, verify_certificate
from es.curation import CandidateEvaluation, CurationResult, selected_certificates
from es.novelty_payloads import certificate_to_dict


def certificate_bank_payload(result: CurationResult) -> dict[str, object]:
    """Build the certificate JSON payload for selected unique families."""
    return {
        "version": 1,
        "source": "family_curation",
        "coverage_modulus": result.coverage_modulus,
        "certificates": [
            certificate_to_dict(certificate)
            for certificate in selected_certificates(result)
        ],
    }


def frontier_payload(
    result: CurationResult,
    *,
    base_paths: Sequence[str],
    candidate_path: str,
    curated_path: str,
) -> dict[str, object]:
    """Build the next-search frontier payload after selected families."""
    return {
        "version": 1,
        "source": "family_curation_frontier",
        "coverage_modulus": result.coverage_modulus,
        "base_paths": list(base_paths),
        "candidate_path": candidate_path,
        "curated_certificate_path": curated_path,
        "newly_covered": _int_list(result.coverage_delta["newly_covered"]),
        "remaining_uncovered_residues": _int_list(
            result.coverage_delta["still_uncovered"]
        ),
    }


def markdown_report(
    result: CurationResult,
    *,
    base_paths: Sequence[str],
    candidate_path: str,
) -> str:
    """Render a human-readable Markdown curation report."""
    lines = [
        "# Curated Novelty Families",
        "",
        "Note: novelty here is relative to the current base certificate bank, "
        "not a global literature claim.",
        "",
        f"- Base files: {', '.join(base_paths)}",
        f"- Candidate file: {candidate_path}",
        f"- Coverage modulus: {result.coverage_modulus}",
        f"- Selected unique families: {len(result.selected_families)}",
        f"- Discarded alternatives: {_alternative_count(result)}",
        f"- Base-covered or rejected candidates: {len(result.skipped)}",
        f"- Newly covered residues: "
        f"{_residue_summary(_int_list(result.coverage_delta['newly_covered']))}",
        f"- Remaining frontier: "
        f"{_residue_summary(_int_list(result.coverage_delta['still_uncovered']))}",
        "",
    ]

    if result.selected_families:
        lines.extend(
            [
                "## Selected Families",
                "",
                "| Family | Source raw candidates | Coverage gain | "
                "Selected representative | Discarded alternatives | Support samples |",
                "|---|---|---:|---|---|---|",
            ]
        )
        for selection in result.selected_families:
            selected = selection.selected
            reduced = _require_reduced(selected)
            source_names = [selected.source.certificate.name] + [
                alternative.source.certificate.name
                for alternative in selection.alternatives
            ]
            lines.append(
                "| "
                f"{_markdown_escape(_family_label(reduced))} | "
                f"{_markdown_escape(', '.join(source_names))} | "
                f"{_residue_summary(selected.coverage_gain)} | "
                f"{_markdown_escape(selected.source.certificate.name)} "
                f"`score={selected.score}` | "
                f"{_markdown_escape(_alternative_summary(selection.alternatives))} | "
                f"{_residue_summary(selected.support_samples)} |"
            )
        lines.append("")

    if result.skipped:
        lines.extend(
            [
                "## Not Stored",
                "",
                "| Source | Status | Reason | Reduced family |",
                "|---|---|---|---|",
            ]
        )
        for evaluation in result.skipped:
            reduced_label = (
                "n/a"
                if evaluation.reduced is None
                else _family_label(evaluation.reduced)
            )
            lines.append(
                "| "
                f"{_markdown_escape(evaluation.source.certificate.name)} | "
                f"{_markdown_escape(evaluation.status)} | "
                f"{_markdown_escape(evaluation.reason)} | "
                f"{_markdown_escape(reduced_label)} |"
            )
        lines.append("")

    return "\n".join(lines) + "\n"


def latex_report(result: CurationResult) -> str:
    """Render selected families as a compact LaTeX review document."""
    lines = [
        r"\documentclass{article}",
        r"\usepackage{amsmath}",
        r"\usepackage[margin=1in]{geometry}",
        r"\begin{document}",
        r"\section*{Curated Novelty Families}",
        (
            "Novelty is relative to the current base certificate bank, "
            "not a global literature claim."
        ),
        "",
    ]
    for index, selection in enumerate(result.selected_families, start=1):
        selected = selection.selected
        certificate = _require_reduced(selected)
        terms = [_term_latex(term) for term in certificate.terms]
        verification = verify_certificate(certificate)
        lines.extend(
            [
                rf"\subsection*{{Family {index}: {_latex_escape(certificate.name)}}}",
                rf"Residue class: \({_latex_residue_class(certificate)}\).",
                r"\[",
                rf"x(n)={terms[0]},\quad y(n)={terms[1]},\quad z(n)={terms[2]}",
                r"\]",
                r"\[",
                (
                    r"\frac{4}{n}="
                    rf"\frac{{1}}{{{terms[0]}}}"
                    rf"+\frac{{1}}{{{terms[1]}}}"
                    rf"+\frac{{1}}{{{terms[2]}}}"
                ),
                r"\]",
                (
                    "Symbolic verification status: "
                    f"{_latex_escape(verification.status)}."
                ),
                (
                    "Support samples: "
                    f"{_latex_escape(', '.join(str(item) for item in selected.support_samples))}."
                ),
                (
                    "Note: novel relative to current base bank, "
                    "not global literature claim."
                ),
                "",
            ]
        )
    lines.append(r"\end{document}")
    return "\n".join(lines) + "\n"


def _require_reduced(evaluation: CandidateEvaluation) -> Certificate:
    if evaluation.reduced is None:
        msg = "accepted evaluation is missing reduced certificate"
        raise ValueError(msg)
    return evaluation.reduced


def _family_label(certificate: Certificate) -> str:
    residues = ",".join(str(residue) for residue in certificate.residues)
    return f"mod {certificate.modulus}; residues {residues}"


def _latex_residue_class(certificate: Certificate) -> str:
    if len(certificate.residues) == 1:
        return (
            f"n \\equiv {certificate.residues[0]} "
            f"\\pmod{{{certificate.modulus}}}"
        )
    residues = ",".join(str(residue) for residue in certificate.residues)
    return f"n \\bmod {certificate.modulus} \\in \\{{{residues}\\}}"


def _term_latex(term: str) -> str:
    n_symbol = sp.Symbol("n", integer=True)
    try:
        return sp.latex(sp.sympify(term, locals={"n": n_symbol}, evaluate=False))
    except (SympifyError, SyntaxError, TypeError):
        return _latex_escape(term)


def _residue_summary(residues: Sequence[int], *, limit: int = 16) -> str:
    residue_list = list(residues)
    if len(residue_list) <= limit:
        return ",".join(str(residue) for residue in residue_list)
    head = ",".join(str(residue) for residue in residue_list[:limit])
    return f"{len(residue_list)} residues ({head},...)"


def _alternative_count(result: CurationResult) -> int:
    return sum(len(selection.alternatives) for selection in result.selected_families)


def _alternative_summary(alternatives: Sequence[CandidateEvaluation]) -> str:
    if not alternatives:
        return "none"
    return "; ".join(
        f"{alternative.source.certificate.name} score={alternative.score}"
        for alternative in alternatives
    )


def _markdown_escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def _latex_escape(value: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in value)


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]
