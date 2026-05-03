"""Grid orchestration for branch-aware solution-bank mining."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
import re

from es.bank import SolutionBankRecord
from es.branch_patterns import mine_branch_polynomial_candidates
from es.candidates import (
    CandidateReport,
    candidate_report_to_dict,
    candidate_to_certificate,
)
from es.certs import Certificate
from es.coverage import coverage_delta
from es.support_patterns import SupportMiningResult, mine_support_polynomial_candidates


ProgressLog = Callable[[str], None]


@dataclass(frozen=True)
class BranchMiningOptions:
    """Options shared by single-residue and grid branch mining."""

    search_mode: str = "strict"
    max_degree: int = 2
    min_samples: int = 5
    max_anchor_records: int = 6
    max_anchor_solutions_per_record: int = 100
    max_candidates: int = 100
    max_coeff_height: int = 10_000
    formula_candidates_per_position: int = 12
    max_formula_trials_per_position: int = 1_000
    max_candidate_combinations: int = 5_000


def parse_residue_list(raw: str, modulus: int) -> tuple[int, ...]:
    """Parse a strict comma-separated residue list."""
    _validate_modulus(modulus)
    if not isinstance(raw, str) or not raw.strip():
        msg = "residues must be a nonempty comma-separated integer list"
        raise ValueError(msg)

    residues: list[int] = []
    seen: set[int] = set()
    for token in raw.split(","):
        stripped = token.strip()
        if not re.fullmatch(r"\d+", stripped):
            msg = f"invalid residue token: {token!r}"
            raise ValueError(msg)

        residue = int(stripped)
        if residue >= modulus:
            msg = f"residue {residue} is outside [0, {modulus})"
            raise ValueError(msg)
        if residue not in seen:
            seen.add(residue)
            residues.append(residue)

    if not residues:
        msg = "at least one residue is required"
        raise ValueError(msg)

    return tuple(residues)


def mine_branch_candidate_grid(
    records: Sequence[SolutionBankRecord],
    *,
    input_data: str,
    modulus: int,
    residues: Sequence[int],
    options: BranchMiningOptions = BranchMiningOptions(),
    base_certificates: Sequence[Certificate] | None = None,
    coverage_modulus: int | None = None,
    notes: Iterable[str] = (),
    progress: ProgressLog | None = None,
) -> dict[str, object]:
    """Mine branch-aware candidates for a deterministic grid of residues."""
    _validate_modulus(modulus)
    _validate_residues(residues, modulus)
    _validate_options(options)
    if coverage_modulus is not None:
        _validate_modulus(coverage_modulus)

    record_list = list(records)
    residue_reports: list[dict[str, object]] = []
    accepted_candidates: list[CandidateReport] = []
    report_notes = list(notes)

    for residue in residues:
        selected_records = _selected_record_count(record_list, modulus, residue)
        _emit_progress(
            progress,
            f"grid residue {residue}: selected_records={selected_records}",
        )
        candidates, search_report = _mine_one_residue(
            record_list,
            modulus=modulus,
            residue=residue,
            options=options,
            selected_records=selected_records,
            progress=progress,
        )
        accepted_candidates.extend(
            candidate for candidate in candidates if candidate.status == "accepted"
        )
        if selected_records == 0:
            report_notes.append(
                f"residue {residue}: no checked solution-bank records selected"
            )

        summary = _candidate_summary(candidates)
        _emit_progress(
            progress,
            (
                f"grid residue {residue}: outcome={search_report['outcome']}; "
                f"candidates={summary['candidates']}; "
                f"accepted={summary['accepted']}; "
                f"rejected={summary['rejected']}; "
                f"needs_review={summary['needs_review']}"
            ),
        )
        residue_reports.append(
            {
                "residue": residue,
                "selected_records": selected_records,
                "summary": summary,
                "candidates": [
                    candidate_report_to_dict(candidate) for candidate in candidates
                ],
                "search": search_report,
            }
        )

    delta_report: dict[str, object] | None = None
    if base_certificates is not None and coverage_modulus is not None:
        delta_report = coverage_delta(
            list(base_certificates),
            [
                candidate_to_certificate(candidate)
                for candidate in accepted_candidates
            ],
            coverage_modulus,
        )

    return {
        "version": 1,
        "source": "branch_pattern_grid",
        "input_data": input_data,
        "input_records": len(record_list),
        "modulus": modulus,
        "residues": list(residues),
        "options": asdict(options),
        "residue_reports": residue_reports,
        "accepted_candidate_count": len(accepted_candidates),
        "coverage_delta": delta_report,
        "notes": report_notes,
    }


def accepted_certificates_payload(report: dict[str, object]) -> dict[str, object]:
    """Extract accepted candidates into the certificate JSON file format."""
    certificates: list[dict[str, object]] = []
    for residue_report in _list_field(report, "residue_reports"):
        for candidate in _list_field(residue_report, "candidates"):
            if not isinstance(candidate, dict) or candidate.get("status") != "accepted":
                continue
            certificates.append(
                {
                    "name": str(candidate["name"]),
                    "modulus": int(candidate["modulus"]),
                    "residues": _int_list(candidate["residues"]),
                    "min_n": int(candidate["min_n"]),
                    "terms": [str(term) for term in _list_field(candidate, "terms")],
                    "description": (
                        "Accepted mined certificate exported from mine-bank-grid."
                    ),
                }
            )

    return {"version": 1, "certificates": certificates}


def _mine_one_residue(
    records: Sequence[SolutionBankRecord],
    *,
    modulus: int,
    residue: int,
    options: BranchMiningOptions,
    selected_records: int,
    progress: ProgressLog | None,
) -> tuple[list[CandidateReport], dict[str, object]]:
    if options.search_mode == "support":
        support_result = mine_support_polynomial_candidates(
            records,
            modulus=modulus,
            residue=residue,
            max_degree=options.max_degree,
            min_samples=options.min_samples,
            max_anchor_records=options.max_anchor_records,
            max_anchor_solutions_per_record=options.max_anchor_solutions_per_record,
            max_candidates=options.max_candidates,
            max_coeff_height=options.max_coeff_height,
            formula_candidates_per_position=options.formula_candidates_per_position,
            max_formula_trials_per_position=options.max_formula_trials_per_position,
            max_candidate_combinations=options.max_candidate_combinations,
            progress=progress,
        )
        return list(support_result.candidates), _support_search_report(support_result)

    candidates = mine_branch_polynomial_candidates(
        list(records),
        modulus=modulus,
        residue=residue,
        max_degree=options.max_degree,
        min_samples=options.min_samples,
        max_anchor_records=options.max_anchor_records,
        max_anchor_solutions_per_record=options.max_anchor_solutions_per_record,
        max_candidates=options.max_candidates,
        max_coeff_height=options.max_coeff_height,
    )
    return candidates, _strict_search_report(candidates, selected_records)


def _candidate_summary(candidates: Sequence[CandidateReport]) -> dict[str, int]:
    summary = {
        "candidates": len(candidates),
        "accepted": sum(candidate.status == "accepted" for candidate in candidates),
        "rejected": sum(candidate.status == "rejected" for candidate in candidates),
        "needs_review": sum(
            candidate.status == "needs_review" for candidate in candidates
        ),
    }
    return summary


def _strict_search_report(
    candidates: Sequence[CandidateReport],
    selected_records: int,
) -> dict[str, object]:
    return {
        "mode": "strict",
        "outcome": _candidate_outcome(candidates, selected_records),
        "budget_exhausted": False,
        "formula_candidate_counts": [0, 0, 0],
        "formula_trial_counts": [0, 0, 0],
        "diagnostics": [],
    }


def _support_search_report(result: SupportMiningResult) -> dict[str, object]:
    return {
        "mode": "support",
        "outcome": result.outcome,
        "budget_exhausted": result.budget_exhausted,
        "formula_candidate_counts": list(result.formula_candidate_counts),
        "formula_trial_counts": list(result.formula_trial_counts),
        "diagnostics": list(result.diagnostics),
    }


def _candidate_outcome(
    candidates: Sequence[CandidateReport],
    selected_records: int,
) -> str:
    if any(candidate.status == "accepted" for candidate in candidates):
        return "accepted"
    if any(candidate.status == "rejected" for candidate in candidates):
        return "rejected"
    if any(candidate.status == "needs_review" for candidate in candidates):
        return "needs_review"
    if selected_records == 0:
        return "no_candidate"
    return "no_candidate"


def _selected_record_count(
    records: Sequence[SolutionBankRecord],
    modulus: int,
    residue: int,
) -> int:
    return sum(
        record.checked
        and bool(record.solutions)
        and record.n % modulus == residue
        for record in records
    )


def _emit_progress(progress: ProgressLog | None, message: str) -> None:
    if progress is not None:
        progress(message)


def _validate_modulus(modulus: int) -> None:
    if type(modulus) is not int or modulus <= 0:
        msg = "modulus must be a positive integer"
        raise ValueError(msg)


def _validate_residues(residues: Sequence[int], modulus: int) -> None:
    if not residues:
        msg = "at least one residue is required"
        raise ValueError(msg)
    if any(
        type(residue) is not int or residue < 0 or residue >= modulus
        for residue in residues
    ):
        msg = "residues must satisfy 0 <= residue < modulus"
        raise ValueError(msg)


def _validate_options(options: BranchMiningOptions) -> None:
    if not isinstance(options, BranchMiningOptions):
        msg = "options must be a BranchMiningOptions instance"
        raise TypeError(msg)
    if options.search_mode not in {"strict", "support"}:
        msg = "search_mode must be either 'strict' or 'support'"
        raise ValueError(msg)
    for field_name, value in asdict(options).items():
        if field_name == "search_mode":
            continue
        if type(value) is not int:
            msg = f"{field_name} must be an integer"
            raise TypeError(msg)
        if field_name == "max_degree":
            if value < 0:
                msg = "max_degree must be a nonnegative integer"
                raise ValueError(msg)
        elif value <= 0:
            msg = f"{field_name} must be a positive integer"
            raise ValueError(msg)


def _list_field(value: object, key: str) -> list[object]:
    if not isinstance(value, dict):
        msg = "report section must be a dictionary"
        raise TypeError(msg)
    field_value = value[key]
    if not isinstance(field_value, list):
        msg = f"{key} must be a list"
        raise TypeError(msg)
    return field_value


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]
