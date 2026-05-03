"""Support-guided polynomial mining over multi-solution banks."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import product
from math import prod

from es.bank import SolutionBankRecord
from es.branch_patterns import (
    MAX_REPORTED_SAMPLES,
    _validate_modulus_and_residue,
    _validate_positive_int,
)
from es.candidates import CandidateReport
from es.certs import Certificate, verify_certificate
from es.support_formulas import (
    FormulaCandidate,
    rank_formulas_for_position,
    triple_support_count,
)


ProgressLog = Callable[[str], None]


@dataclass(frozen=True)
class SupportMiningResult:
    """Candidate reports and audit metadata for support-guided mining."""

    candidates: tuple[CandidateReport, ...]
    formula_candidate_counts: tuple[int, int, int]
    formula_trial_counts: tuple[int, int, int]
    outcome: str
    budget_exhausted: bool
    diagnostics: tuple[str, ...] = ()


def mine_support_polynomial_candidates(
    records: Sequence[SolutionBankRecord],
    *,
    modulus: int,
    residue: int,
    max_degree: int,
    min_samples: int,
    max_anchor_records: int,
    max_anchor_solutions_per_record: int,
    max_candidates: int,
    max_coeff_height: int,
    formula_candidates_per_position: int,
    max_formula_trials_per_position: int,
    max_candidate_combinations: int,
    progress: ProgressLog | None = None,
) -> SupportMiningResult:
    """Mine candidates by ranking formulas before combining triples."""
    _validate_inputs(
        modulus=modulus,
        residue=residue,
        max_degree=max_degree,
        min_samples=min_samples,
        max_anchor_records=max_anchor_records,
        max_anchor_solutions_per_record=max_anchor_solutions_per_record,
        max_candidates=max_candidates,
        max_coeff_height=max_coeff_height,
        formula_candidates_per_position=formula_candidates_per_position,
        max_formula_trials_per_position=max_formula_trials_per_position,
        max_candidate_combinations=max_candidate_combinations,
    )

    selected = sorted(
        (
            record
            for record in records
            if record.checked and record.solutions and record.n % modulus == residue
        ),
        key=lambda record: record.n,
    )
    if not selected:
        _emit_progress(
            progress,
            f"support residue {residue}: no checked solution-bank records selected",
        )
        return SupportMiningResult(
            candidates=(),
            formula_candidate_counts=(0, 0, 0),
            formula_trial_counts=(0, 0, 0),
            outcome="no_candidate",
            budget_exhausted=False,
            diagnostics=("no checked solution-bank records selected",),
        )

    sample_count = len(selected)
    samples = tuple(record.n for record in selected[:MAX_REPORTED_SAMPLES])
    min_n = selected[0].n
    if sample_count < min_samples:
        name = (
            f"support_candidate_mod_{modulus}_residue_{residue}_deg_"
            f"{max_degree}_0"
        )
        candidate = CandidateReport(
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
            support_count=sample_count,
            diagnostics=(
                f"need at least {min_samples} checked samples; got {sample_count}",
            ),
        )
        return SupportMiningResult(
            candidates=(candidate,),
            formula_candidate_counts=(0, 0, 0),
            formula_trial_counts=(0, 0, 0),
            outcome="needs_review",
            budget_exhausted=False,
        )

    formula_groups: list[tuple[FormulaCandidate, ...]] = []
    trial_counts: list[int] = []
    budget_exhausted = False
    diagnostics: list[str] = []
    anchor_records = selected[:max_anchor_records]
    _emit_progress(
        progress,
        (
            f"support residue {residue}: samples={sample_count}; "
            f"anchor_records={len(anchor_records)}"
        ),
    )

    for position in range(3):
        _emit_progress(
            progress,
            f"support residue {residue}: position {position + 1}/3 ranking formulas",
        )
        formulas, trials, exhausted = rank_formulas_for_position(
            anchor_records,
            selected,
            position=position,
            max_degree=max_degree,
            min_samples=min_samples,
            max_anchor_solutions_per_record=max_anchor_solutions_per_record,
            max_coeff_height=max_coeff_height,
            formula_candidates_per_position=formula_candidates_per_position,
            max_formula_trials=max_formula_trials_per_position,
        )
        formula_groups.append(formulas)
        trial_counts.append(trials)
        budget_exhausted = budget_exhausted or exhausted
        _emit_progress(
            progress,
            (
                f"support residue {residue}: position {position + 1}/3 done; "
                f"formulas={len(formulas)}; trials={trials}; "
                f"budget_exhausted={str(exhausted).lower()}"
            ),
        )
        if not formulas:
            diagnostics.append(f"position {position}: no supported formulas found")

    formula_counts = tuple(len(group) for group in formula_groups)
    if any(count == 0 for count in formula_counts):
        _emit_progress(
            progress,
            (
                f"support residue {residue}: stopped; "
                f"formula_counts={list(formula_counts)}"
            ),
        )
        return SupportMiningResult(
            candidates=(),
            formula_candidate_counts=_int_triple(formula_counts),
            formula_trial_counts=_int_triple(tuple(trial_counts)),
            outcome="budget_exhausted" if budget_exhausted else "no_candidate",
            budget_exhausted=budget_exhausted,
            diagnostics=tuple(diagnostics),
        )

    candidates: list[CandidateReport] = []
    seen_terms: set[tuple[str, str, str]] = set()
    total_combinations = prod(len(group) for group in formula_groups)
    combination_budget_exhausted = total_combinations > max_candidate_combinations
    budget_exhausted = budget_exhausted or combination_budget_exhausted
    combination_limit = min(total_combinations, max_candidate_combinations)
    progress_interval = _progress_interval(combination_limit)
    _emit_progress(
        progress,
        (
            f"support residue {residue}: testing combinations="
            f"{combination_limit}/{total_combinations}"
        ),
    )

    for combination_index, formulas in enumerate(product(*formula_groups), start=1):
        if combination_index > max_candidate_combinations:
            break
        if progress_interval and combination_index % progress_interval == 0:
            _emit_progress(
                progress,
                (
                    f"support residue {residue}: tested "
                    f"{combination_index}/{combination_limit} combinations; "
                    f"candidates={len(candidates)}"
                ),
            )

        term_strings = tuple(formula.text for formula in formulas)
        if term_strings in seen_terms:
            continue
        seen_terms.add(term_strings)

        support_count = triple_support_count(
            tuple(formula.expr for formula in formulas),
            selected,
        )
        if support_count < min_samples:
            continue

        candidate = _verify_supported_candidate(
            name=(
                f"support_candidate_mod_{modulus}_residue_{residue}_deg_"
                f"{max(formula.degree for formula in formulas)}_{len(candidates)}"
            ),
            modulus=modulus,
            residue=residue,
            min_n=min_n,
            term_strings=term_strings,
            sample_count=sample_count,
            samples=samples,
            support_count=support_count,
        )
        candidates.append(candidate)
        if candidate.status == "accepted":
            _emit_progress(
                progress,
                (
                    f"support residue {residue}: accepted "
                    f"{candidate.name}; support={support_count}"
                ),
            )
        if len(candidates) >= max_candidates:
            budget_exhausted = budget_exhausted or len(seen_terms) < total_combinations
            break

    outcome = _support_outcome(candidates, budget_exhausted)
    _emit_progress(
        progress,
        (
            f"support residue {residue}: outcome={outcome}; "
            f"candidates={len(candidates)}; "
            f"budget_exhausted={str(budget_exhausted).lower()}"
        ),
    )
    return SupportMiningResult(
        candidates=tuple(candidates),
        formula_candidate_counts=_int_triple(formula_counts),
        formula_trial_counts=_int_triple(tuple(trial_counts)),
        outcome=outcome,
        budget_exhausted=budget_exhausted,
        diagnostics=tuple(diagnostics),
    )


def _verify_supported_candidate(
    *,
    name: str,
    modulus: int,
    residue: int,
    min_n: int,
    term_strings: tuple[str, str, str],
    sample_count: int,
    samples: tuple[int, ...],
    support_count: int,
) -> CandidateReport:
    verification = verify_certificate(
        Certificate(
            name=name,
            modulus=modulus,
            residues=(residue,),
            min_n=min_n,
            terms=term_strings,
            description="Mined support-guided polynomial candidate.",
        )
    )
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
            support_count=support_count,
        )

    diagnostics = tuple(
        f"failed symbolic certificate verification: {reason}"
        for reason in verification.reasons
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
        support_count=support_count,
        diagnostics=diagnostics,
    )


def _support_outcome(
    candidates: Sequence[CandidateReport],
    budget_exhausted: bool,
) -> str:
    if any(candidate.status == "accepted" for candidate in candidates):
        return "accepted"
    if budget_exhausted:
        return "budget_exhausted"
    if any(candidate.status == "rejected" for candidate in candidates):
        return "rejected"
    if any(candidate.status == "needs_review" for candidate in candidates):
        return "needs_review"
    return "no_candidate"


def _int_triple(values: tuple[int, ...]) -> tuple[int, int, int]:
    if len(values) != 3:
        msg = "expected exactly three values"
        raise ValueError(msg)
    return (int(values[0]), int(values[1]), int(values[2]))


def _progress_interval(total: int) -> int:
    if total <= 100:
        return 0
    return max(100, total // 10)


def _emit_progress(progress: ProgressLog | None, message: str) -> None:
    if progress is not None:
        progress(message)


def _validate_inputs(
    *,
    modulus: int,
    residue: int,
    max_degree: int,
    min_samples: int,
    max_anchor_records: int,
    max_anchor_solutions_per_record: int,
    max_candidates: int,
    max_coeff_height: int,
    formula_candidates_per_position: int,
    max_formula_trials_per_position: int,
    max_candidate_combinations: int,
) -> None:
    _validate_modulus_and_residue(modulus, residue)
    _validate_positive_int(min_samples, "min_samples")
    _validate_positive_int(max_anchor_records, "max_anchor_records")
    _validate_positive_int(
        max_anchor_solutions_per_record,
        "max_anchor_solutions_per_record",
    )
    _validate_positive_int(max_candidates, "max_candidates")
    _validate_positive_int(max_coeff_height, "max_coeff_height")
    _validate_positive_int(
        formula_candidates_per_position,
        "formula_candidates_per_position",
    )
    _validate_positive_int(
        max_formula_trials_per_position,
        "max_formula_trials_per_position",
    )
    _validate_positive_int(max_candidate_combinations, "max_candidate_combinations")
    if type(max_degree) is not int or max_degree < 0:
        msg = "max_degree must be a nonnegative integer"
        raise ValueError(msg)
