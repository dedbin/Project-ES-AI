from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest
import sympy as sp

from es.candidates import candidate_to_certificate
from es.certs import verify_certificate
from es.cli import main
from es.data import generate_solution_bank
from es.bank import SolutionBankRecord, load_solution_bank_records
from es.branch_patterns import mine_branch_polynomial_candidates


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-branch-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@pytest.mark.parametrize(
    ("modulus", "residue", "expected_terms"),
    [
        (3, 2, ("(n + 1)/3", "n", "n*(n + 1)/3")),
        (3, 0, ("n/3", "n + 1", "n*(n + 1)")),
        (2, 0, ("n/2", "n/2 + 1", "(n/2) * (n/2 + 1)")),
    ],
)
def test_branch_miner_rediscovers_basic_families_from_generated_bank(
    workspace_tmp_path: Path,
    modulus: int,
    residue: int,
    expected_terms: tuple[str, str, str],
) -> None:
    records = _generated_bank_records(workspace_tmp_path)

    candidates = mine_branch_polynomial_candidates(
        records,
        modulus=modulus,
        residue=residue,
    )

    assert any(candidate.status == "accepted" for candidate in candidates)
    assert any(_terms_match(candidate.terms, expected_terms) for candidate in candidates)
    _assert_accepted_candidates_verify(candidates)


def test_branch_miner_does_not_accept_sample_only_fake_branch() -> None:
    records = [
        SolutionBankRecord(n=15, solutions=((6, 15, 30),), checked=True),
        SolutionBankRecord(n=45, solutions=((20, 45, 60),), checked=True),
        SolutionBankRecord(n=90, solutions=((42, 90, 105),), checked=True),
    ]

    candidates = mine_branch_polynomial_candidates(
        records,
        modulus=15,
        residue=0,
        min_samples=3,
        max_anchor_records=3,
    )

    assert not any(candidate.status == "accepted" for candidate in candidates)


def test_generate_bank_and_mine_bank_patterns_cli(workspace_tmp_path: Path) -> None:
    bank_path = workspace_tmp_path / "bank_30.jsonl"
    report_path = workspace_tmp_path / "bank_mod3_r2.json"

    generate_exit = main(
        [
            "generate-bank",
            "--limit",
            "30",
            "--max-solutions",
            "100",
            "--out",
            str(bank_path),
        ]
    )
    mine_exit = main(
        [
            "mine-bank-patterns",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--residue",
            "2",
            "--out",
            str(report_path),
        ]
    )

    assert generate_exit == 0
    assert mine_exit == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["source"] == "branch_pattern_mining"
    assert report["options"] == {
        "max_anchor_records": 6,
        "max_anchor_solutions_per_record": 100,
        "max_candidates": 100,
        "max_coeff_height": 10000,
        "max_degree": 2,
        "min_samples": 5,
    }
    assert any(candidate["status"] == "accepted" for candidate in report["candidates"])


def _generated_bank_records(path: Path) -> list[SolutionBankRecord]:
    bank_path = path / "bank_30.jsonl"
    generate_solution_bank(30, bank_path, max_solutions=100)
    return load_solution_bank_records(bank_path)


def _assert_accepted_candidates_verify(candidates: list[object]) -> None:
    for candidate in candidates:
        if getattr(candidate, "status") != "accepted":
            continue
        certificate = candidate_to_certificate(candidate)
        assert verify_certificate(certificate).accepted


def _terms_match(candidate_terms: tuple[str, ...], expected_terms: tuple[str, ...]) -> bool:
    if len(candidate_terms) != len(expected_terms):
        return False

    n_symbol = sp.Symbol("n")
    for candidate_term, expected_term in zip(candidate_terms, expected_terms, strict=True):
        candidate_expr = sp.sympify(candidate_term, locals={"n": n_symbol})
        expected_expr = sp.sympify(expected_term, locals={"n": n_symbol})
        if sp.simplify(candidate_expr - expected_expr) != 0:
            return False

    return True
