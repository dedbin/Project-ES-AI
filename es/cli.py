"""Command line interface for the exact Erdős-Straus workbench."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from es.bank import load_solution_bank_records
from es.branch_patterns import mine_branch_polynomial_candidates
from es.candidates import branch_mining_report_to_dict, mining_report_to_dict
from es.certs import Certificate, load_certificates, verify_certificate
from es.core import normalize_terms, verify_triple
from es.coverage import coverage_report
from es.curation import curate_certificate_sources
from es.curation_reports import (
    certificate_bank_payload,
    frontier_payload,
    latex_report,
    markdown_report,
)
from es.curation_sources import load_candidate_sources
from es.data import generate_solution_bank, generate_solutions
from es.grid_mining import (
    BranchMiningOptions,
    accepted_certificates_payload,
    mine_branch_candidate_grid,
    parse_residue_list,
)
from es.novelty import classify_certificate_bank
from es.novelty_search import run_checkpointed_novelty_search
from es.patterns import (
    filter_records,
    load_solution_records,
    mine_candidate_for_residue,
)
from es.solver import solve_n


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m es.cli")
    subparsers = parser.add_subparsers(required=True)

    verify_parser = subparsers.add_parser("verify-triple")
    verify_parser.add_argument("--n", type=int, required=True)
    verify_parser.add_argument("--terms", required=True)
    verify_parser.set_defaults(func=_cmd_verify_triple)

    solve_parser = subparsers.add_parser("solve")
    solve_parser.add_argument("--n", type=int, required=True)
    solve_parser.add_argument("--max-solutions", type=int, default=1)
    solve_parser.set_defaults(func=_cmd_solve)

    certs_parser = subparsers.add_parser("check-certs")
    certs_parser.add_argument("--path", required=True)
    certs_parser.set_defaults(func=_cmd_check_certs)

    classify_parser = subparsers.add_parser("classify-certs")
    classify_parser.add_argument("--base", action="append", required=True)
    classify_parser.add_argument("--path", required=True)
    classify_parser.add_argument("--lift-bound", type=int, default=120)
    classify_parser.add_argument("--coverage-modulus", type=int, required=True)
    classify_parser.set_defaults(func=_cmd_classify_certs)

    curate_parser = subparsers.add_parser("curate-certs")
    curate_parser.add_argument("--base", action="append", required=True)
    curate_parser.add_argument("--path", required=True)
    curate_parser.add_argument("--coverage-modulus", type=int, required=True)
    curate_parser.add_argument("--out", required=True)
    curate_parser.add_argument("--report", required=True)
    curate_parser.add_argument("--latex", required=True)
    curate_parser.add_argument(
        "--frontier-out",
        default="temp/search_frontier_after_curated.json",
    )
    curate_parser.set_defaults(func=_cmd_curate_certs)

    coverage_parser = subparsers.add_parser("coverage")
    coverage_parser.add_argument("--path", required=True)
    coverage_parser.add_argument("--modulus", type=int, required=True)
    coverage_parser.set_defaults(func=_cmd_coverage)

    generate_parser = subparsers.add_parser("generate")
    generate_parser.add_argument("--limit", type=int, required=True)
    generate_parser.add_argument("--out", required=True)
    generate_parser.add_argument("--primes-only", action="store_true")
    generate_parser.set_defaults(func=_cmd_generate)

    generate_bank_parser = subparsers.add_parser("generate-bank")
    generate_bank_parser.add_argument("--limit", type=int, required=True)
    generate_bank_parser.add_argument("--max-solutions", type=int, default=100)
    generate_bank_parser.add_argument("--out", required=True)
    generate_bank_parser.add_argument("--primes-only", action="store_true")
    generate_bank_parser.set_defaults(func=_cmd_generate_bank)

    mine_parser = subparsers.add_parser("mine-patterns")
    mine_parser.add_argument("--data", required=True)
    mine_parser.add_argument("--modulus", type=int, required=True)
    mine_parser.add_argument("--residue", type=int, required=True)
    mine_parser.add_argument("--out", required=True)
    mine_parser.add_argument("--primes-only", action="store_true")
    mine_parser.add_argument("--min-samples", type=int, default=5)
    mine_parser.add_argument("--max-degree", type=int, default=2)
    mine_parser.add_argument("--max-coeff-height", type=int, default=10_000)
    mine_parser.set_defaults(func=_cmd_mine_patterns)

    mine_bank_parser = subparsers.add_parser("mine-bank-patterns")
    mine_bank_parser.add_argument("--data", required=True)
    mine_bank_parser.add_argument("--modulus", type=int, required=True)
    mine_bank_parser.add_argument("--residue", type=int, required=True)
    mine_bank_parser.add_argument("--out", required=True)
    mine_bank_parser.add_argument("--max-degree", type=int, default=2)
    mine_bank_parser.add_argument("--min-samples", type=int, default=5)
    mine_bank_parser.add_argument("--max-anchor-records", type=int, default=6)
    mine_bank_parser.add_argument(
        "--max-anchor-solutions-per-record",
        type=int,
        default=100,
    )
    mine_bank_parser.add_argument("--max-candidates", type=int, default=100)
    mine_bank_parser.add_argument("--max-coeff-height", type=int, default=10_000)
    mine_bank_parser.set_defaults(func=_cmd_mine_bank_patterns)

    mine_grid_parser = subparsers.add_parser("mine-bank-grid")
    mine_grid_parser.add_argument("--data", required=True)
    mine_grid_parser.add_argument("--modulus", type=int, required=True)
    mine_grid_parser.add_argument("--residues", required=True)
    mine_grid_parser.add_argument("--out", required=True)
    mine_grid_parser.add_argument(
        "--search-mode",
        choices=("strict", "support"),
        default="strict",
    )
    mine_grid_parser.add_argument("--max-degree", type=int, default=2)
    mine_grid_parser.add_argument("--min-samples", type=int, default=5)
    mine_grid_parser.add_argument("--max-anchor-records", type=int, default=6)
    mine_grid_parser.add_argument(
        "--max-anchor-solutions-per-record",
        type=int,
        default=100,
    )
    mine_grid_parser.add_argument("--max-candidates", type=int, default=100)
    mine_grid_parser.add_argument("--max-coeff-height", type=int, default=10_000)
    mine_grid_parser.add_argument(
        "--formula-candidates-per-position",
        type=int,
        default=12,
    )
    mine_grid_parser.add_argument(
        "--max-formula-trials-per-position",
        type=int,
        default=1_000,
    )
    mine_grid_parser.add_argument(
        "--max-candidate-combinations",
        type=int,
        default=5_000,
    )
    mine_grid_parser.add_argument("--base-certs")
    mine_grid_parser.add_argument("--coverage-modulus", type=int)
    mine_grid_parser.add_argument("--accepted-certs-out")
    mine_grid_parser.set_defaults(func=_cmd_mine_bank_grid)

    novelty_parser = subparsers.add_parser("novelty-search")
    novelty_parser.add_argument("--data", required=True)
    novelty_parser.add_argument("--modulus", type=int, default=840)
    novelty_parser.add_argument("--base", action="append", required=True)
    novelty_parser.add_argument("--residues")
    novelty_parser.add_argument("--out", default="temp/novelty_search_report.json")
    novelty_parser.add_argument(
        "--checkpoint",
        default="temp/novelty_search_checkpoint.json",
    )
    novelty_parser.add_argument(
        "--accepted-certs-out",
        default="certificates/novelty_candidates.json",
    )
    novelty_parser.add_argument("--resume", action="store_true")
    novelty_parser.add_argument("--family-aware", action="store_true")
    novelty_parser.add_argument("--max-residues-per-run", type=int)
    novelty_parser.add_argument("--coverage-modulus", type=int, default=840)
    novelty_parser.add_argument("--lift-bound", type=int, default=120)
    novelty_parser.add_argument(
        "--search-mode",
        choices=("support",),
        default="support",
    )
    novelty_parser.add_argument("--max-degree", type=int, default=2)
    novelty_parser.add_argument("--min-samples", type=int, default=5)
    novelty_parser.add_argument("--max-anchor-records", type=int, default=6)
    novelty_parser.add_argument(
        "--max-anchor-solutions-per-record",
        type=int,
        default=100,
    )
    novelty_parser.add_argument("--max-candidates", type=int, default=100)
    novelty_parser.add_argument("--max-coeff-height", type=int, default=10_000)
    novelty_parser.add_argument(
        "--formula-candidates-per-position",
        type=int,
        default=12,
    )
    novelty_parser.add_argument(
        "--max-formula-trials-per-position",
        type=int,
        default=1_000,
    )
    novelty_parser.add_argument(
        "--max-candidate-combinations",
        type=int,
        default=5_000,
    )
    novelty_parser.set_defaults(func=_cmd_novelty_search)

    return parser


def _cmd_verify_triple(args: argparse.Namespace) -> int:
    terms = _parse_terms(args.terms)
    if verify_triple(args.n, terms):
        print("VALID")
        return 0

    print("INVALID")
    return 1


def _cmd_solve(args: argparse.Namespace) -> int:
    solutions = solve_n(args.n, max_solutions=args.max_solutions)
    print(f"n={args.n}")
    if not solutions:
        print("terms=null")
        print("checked=false")
        return 1

    terms = solutions[0]
    print(f"terms={list(terms)}")
    print(f"checked={str(verify_triple(args.n, terms)).lower()}")
    return 0


def _cmd_check_certs(args: argparse.Namespace) -> int:
    reports = [verify_certificate(cert) for cert in load_certificates(args.path)]
    accepted = sum(report.accepted for report in reports)
    rejected = sum(report.status == "rejected" for report in reports)
    needs_review = sum(report.status == "needs_review" for report in reports)
    print(f"accepted: {accepted}")
    print(f"rejected: {rejected}")
    if needs_review:
        print(f"needs_review: {needs_review}")
    return 0 if rejected == 0 and needs_review == 0 else 1


def _cmd_classify_certs(args: argparse.Namespace) -> int:
    try:
        base_certificates = _load_base_certificates(args.base)
        candidate_certificates = load_certificates(args.path)
        report = classify_certificate_bank(
            base_certificates,
            candidate_certificates,
            lift_bound=args.lift_bound,
            coverage_modulus=args.coverage_modulus,
        )
    except (OSError, KeyError, TypeError, ValueError) as exc:
        _print_error(str(exc))
        return 2

    report["base_paths"] = list(args.base)
    report["path"] = args.path
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0


def _cmd_curate_certs(args: argparse.Namespace) -> int:
    try:
        base_certificates = _load_base_certificates(args.base)
        candidate_sources = load_candidate_sources(args.path)
        result = curate_certificate_sources(
            base_certificates,
            candidate_sources,
            coverage_modulus=args.coverage_modulus,
        )
        _write_json_payload(args.out, certificate_bank_payload(result))
        _write_text(
            args.report,
            markdown_report(
                result,
                base_paths=args.base,
                candidate_path=args.path,
            ),
        )
        _write_text(args.latex, latex_report(result))
        _write_json_payload(
            args.frontier_out,
            frontier_payload(
                result,
                base_paths=args.base,
                candidate_path=args.path,
                curated_path=args.out,
            ),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        _print_error(str(exc))
        return 2

    print(f"candidate sources: {len(candidate_sources)}")
    print(f"selected families: {len(result.selected_families)}")
    discarded = sum(len(item.alternatives) for item in result.selected_families)
    print(f"discarded alternatives: {discarded}")
    print(f"wrote: {args.out}")
    print(f"report: {args.report}")
    print(f"latex: {args.latex}")
    print(f"frontier: {args.frontier_out}")
    return 0


def _cmd_coverage(args: argparse.Namespace) -> int:
    report = coverage_report(load_certificates(args.path), args.modulus)
    print(f"covered: {report['covered']}")
    print(f"uncovered: {report['uncovered']}")
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    generate_solutions(args.limit, args.out, primes_only=args.primes_only)
    print(f"wrote: {args.out}")
    return 0


def _cmd_generate_bank(args: argparse.Namespace) -> int:
    generate_solution_bank(
        args.limit,
        args.out,
        max_solutions=args.max_solutions,
        primes_only=args.primes_only,
    )
    print(f"wrote: {args.out}")
    return 0


def _cmd_mine_patterns(args: argparse.Namespace) -> int:
    records = load_solution_records(args.data)
    selected = filter_records(
        records,
        checked_only=True,
        primes_only=args.primes_only,
        residue_modulus=args.modulus,
        residue=args.residue,
    )
    candidate = mine_candidate_for_residue(
        selected,
        modulus=args.modulus,
        residue=args.residue,
        max_degree=args.max_degree,
        min_samples=args.min_samples,
        max_coeff_height=args.max_coeff_height,
    )
    candidates = [] if candidate is None else [candidate]
    notes = []
    if candidate is None:
        notes.append("no checked records selected for this residue")

    report = mining_report_to_dict(
        input_data=args.data,
        input_records=len(records),
        selected_records=len(selected),
        modulus=args.modulus,
        residue=args.residue,
        candidates=candidates,
        primes_only=args.primes_only,
        min_samples=args.min_samples,
        max_degree=args.max_degree,
        max_coeff_height=args.max_coeff_height,
        notes=notes,
    )

    output_path = Path(args.out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    accepted = sum(item.status == "accepted" for item in candidates)
    rejected = sum(item.status == "rejected" for item in candidates)
    needs_review = sum(item.status == "needs_review" for item in candidates)
    print(f"input records: {len(records)}")
    print(f"selected records: {len(selected)}")
    print(f"candidates: {len(candidates)}")
    print(f"accepted: {accepted}")
    print(f"rejected: {rejected}")
    print(f"needs_review: {needs_review}")
    print(f"wrote: {args.out}")
    return 0


def _cmd_mine_bank_patterns(args: argparse.Namespace) -> int:
    records = load_solution_bank_records(args.data)
    selected_records = [
        record
        for record in records
        if record.checked
        and record.solutions
        and record.n % args.modulus == args.residue
    ]
    candidates = mine_branch_polynomial_candidates(
        records,
        modulus=args.modulus,
        residue=args.residue,
        max_degree=args.max_degree,
        min_samples=args.min_samples,
        max_anchor_records=args.max_anchor_records,
        max_anchor_solutions_per_record=args.max_anchor_solutions_per_record,
        max_candidates=args.max_candidates,
        max_coeff_height=args.max_coeff_height,
    )
    notes = []
    if not selected_records:
        notes.append("no checked solution-bank records selected for this residue")

    report = branch_mining_report_to_dict(
        input_data=args.data,
        input_records=len(records),
        selected_records=len(selected_records),
        modulus=args.modulus,
        residue=args.residue,
        candidates=candidates,
        max_degree=args.max_degree,
        min_samples=args.min_samples,
        max_anchor_records=args.max_anchor_records,
        max_anchor_solutions_per_record=args.max_anchor_solutions_per_record,
        max_candidates=args.max_candidates,
        max_coeff_height=args.max_coeff_height,
        notes=notes,
    )

    output_path = Path(args.out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    accepted = sum(item.status == "accepted" for item in candidates)
    rejected = sum(item.status == "rejected" for item in candidates)
    needs_review = sum(item.status == "needs_review" for item in candidates)
    print(f"input records: {len(records)}")
    print(f"selected records: {len(selected_records)}")
    print(f"candidates: {len(candidates)}")
    print(f"accepted: {accepted}")
    print(f"rejected: {rejected}")
    print(f"needs_review: {needs_review}")
    print(f"wrote: {args.out}")
    return 0


def _cmd_mine_bank_grid(args: argparse.Namespace) -> int:
    if (args.base_certs is None) != (args.coverage_modulus is None):
        _print_error("--base-certs and --coverage-modulus must be provided together")
        return 2

    try:
        records = load_solution_bank_records(args.data)
        residues = parse_residue_list(args.residues, args.modulus)
        base_certificates = (
            None if args.base_certs is None else load_certificates(args.base_certs)
        )
        report = mine_branch_candidate_grid(
            records,
            input_data=args.data,
            modulus=args.modulus,
            residues=residues,
            options=BranchMiningOptions(
                search_mode=args.search_mode,
                max_degree=args.max_degree,
                min_samples=args.min_samples,
                max_anchor_records=args.max_anchor_records,
                max_anchor_solutions_per_record=args.max_anchor_solutions_per_record,
                max_candidates=args.max_candidates,
                max_coeff_height=args.max_coeff_height,
                formula_candidates_per_position=args.formula_candidates_per_position,
                max_formula_trials_per_position=args.max_formula_trials_per_position,
                max_candidate_combinations=args.max_candidate_combinations,
            ),
            base_certificates=base_certificates,
            coverage_modulus=args.coverage_modulus,
        )

        output_path = Path(args.out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        if args.accepted_certs_out is not None:
            accepted_path = Path(args.accepted_certs_out)
            accepted_path.parent.mkdir(parents=True, exist_ok=True)
            accepted_path.write_text(
                json.dumps(
                    accepted_certificates_payload(report),
                    indent=2,
                    sort_keys=True,
                    allow_nan=False,
                )
                + "\n",
                encoding="utf-8",
            )
    except (OSError, TypeError, ValueError) as exc:
        _print_error(str(exc))
        return 2

    print(f"input records: {len(records)}")
    print(f"residues: {list(residues)}")
    print(f"residue reports: {len(report['residue_reports'])}")
    print(f"accepted candidates: {report['accepted_candidate_count']}")
    print(f"wrote: {args.out}")
    if args.accepted_certs_out is not None:
        print(f"accepted certificates: {args.accepted_certs_out}")
    return 0


def _cmd_novelty_search(args: argparse.Namespace) -> int:
    try:
        _print_novelty_progress(f"loading data: {args.data}")
        records = load_solution_bank_records(args.data)
        _print_novelty_progress(f"loaded records: {len(records)}")
        _print_novelty_progress(
            f"loading base certificates: {', '.join(args.base)}"
        )
        base_certificates = _load_base_certificates(args.base)
        _print_novelty_progress(
            f"loaded base certificates: {len(base_certificates)}"
        )
        residues = (
            None
            if args.residues is None
            else parse_residue_list(args.residues, args.modulus)
        )
        if residues is not None:
            _print_novelty_progress(f"explicit residues: {list(residues)}")
        report = run_checkpointed_novelty_search(
            records,
            input_data=args.data,
            modulus=args.modulus,
            base_certificates=base_certificates,
            coverage_modulus=args.coverage_modulus,
            lift_bound=args.lift_bound,
            options=BranchMiningOptions(
                search_mode=args.search_mode,
                max_degree=args.max_degree,
                min_samples=args.min_samples,
                max_anchor_records=args.max_anchor_records,
                max_anchor_solutions_per_record=(
                    args.max_anchor_solutions_per_record
                ),
                max_candidates=args.max_candidates,
                max_coeff_height=args.max_coeff_height,
                formula_candidates_per_position=(
                    args.formula_candidates_per_position
                ),
                max_formula_trials_per_position=(
                    args.max_formula_trials_per_position
                ),
                max_candidate_combinations=args.max_candidate_combinations,
            ),
            out_path=args.out,
            checkpoint_path=args.checkpoint,
            accepted_certs_out=args.accepted_certs_out,
            residues=residues,
            resume=args.resume,
            family_aware=args.family_aware,
            max_residues_per_run=args.max_residues_per_run,
            progress=_print_novelty_progress,
        )
    except (OSError, KeyError, TypeError, ValueError) as exc:
        _print_error(str(exc))
        return 2

    print(f"input records: {len(records)}")
    print(f"status: {report['status']}")
    print(f"processed residues: {len(report['processed_residues'])}")
    print(f"remaining residues: {len(report['remaining_residues'])}")
    print(f"accepted candidates: {report['accepted_candidate_count']}")
    print(f"novelty candidates: {report['novelty_candidate_count']}")
    print(f"wrote: {args.out}")
    print(f"checkpoint: {args.checkpoint}")
    if report["accepted_candidate_count"] and args.accepted_certs_out is not None:
        print(f"accepted certificates: {args.accepted_certs_out}")
    return 130 if report["status"] == "interrupted" else 0


def _parse_terms(raw: str) -> tuple[int, int, int]:
    values = tuple(int(part.strip()) for part in raw.split(","))
    return normalize_terms(values)


def _load_base_certificates(paths: list[str]) -> list[Certificate]:
    certificates: list[Certificate] = []
    for path in paths:
        certificates.extend(load_certificates(path))
    return certificates


def _write_json_payload(path: str, payload: dict[str, object]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _write_text(path: str, content: str) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def _print_error(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)


def _print_novelty_progress(message: str) -> None:
    print(f"[novelty-search] {message}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
