"""Command line interface for the exact Erdős-Straus workbench."""

from __future__ import annotations

import argparse
import sys

from es.certs import load_certificates, verify_certificate
from es.core import normalize_terms, verify_triple
from es.coverage import coverage_report
from es.data import generate_solutions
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


def _parse_terms(raw: str) -> tuple[int, int, int]:
    values = tuple(int(part.strip()) for part in raw.split(","))
    return normalize_terms(values)


if __name__ == "__main__":
    sys.exit(main())
