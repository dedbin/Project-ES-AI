"""Command line interface for the exact Erdős-Straus workbench."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from es.bank import load_solution_bank_records
from es.branch_patterns import mine_branch_polynomial_candidates
from es.candidates import branch_mining_report_to_dict, mining_report_to_dict
from es.certs import load_certificates, verify_certificate
from es.core import normalize_terms, verify_triple
from es.coverage import coverage_report
from es.data import generate_solution_bank, generate_solutions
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


def _parse_terms(raw: str) -> tuple[int, int, int]:
    values = tuple(int(part.strip()) for part in raw.split(","))
    return normalize_terms(values)


if __name__ == "__main__":
    sys.exit(main())
