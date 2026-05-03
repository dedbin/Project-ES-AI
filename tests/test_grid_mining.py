from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from es.bank import SolutionBankRecord, load_solution_bank_records
from es.cli import main
from es.certs import load_certificates, verify_certificate
from es.data import generate_solution_bank
from es.grid_mining import (
    BranchMiningOptions,
    mine_branch_candidate_grid,
    parse_residue_list,
)


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-grid-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_parse_residue_list_accepts_whitespace_and_removes_duplicates() -> None:
    assert parse_residue_list(" 2, 0,2 ", 3) == (2, 0)


@pytest.mark.parametrize("raw", ["", "   ", "1,,2", "1,a"])
def test_parse_residue_list_rejects_invalid_input(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_residue_list(raw, 3)


def test_parse_residue_list_rejects_out_of_range_residue() -> None:
    with pytest.raises(ValueError, match="outside"):
        parse_residue_list("0,3", 3)


def test_grid_mining_rediscovers_basic_residues(
    workspace_tmp_path: Path,
) -> None:
    records, bank_path = _generated_bank_records(workspace_tmp_path)

    report = mine_branch_candidate_grid(
        records,
        input_data=str(bank_path),
        modulus=3,
        residues=(0, 2),
    )

    assert report["source"] == "branch_pattern_grid"
    assert report["input_records"] == len(records)
    assert report["residues"] == [0, 2]
    assert report["coverage_delta"] is None
    assert report["accepted_candidate_count"] >= 2

    residue_reports = report["residue_reports"]
    assert isinstance(residue_reports, list)
    assert [item["residue"] for item in residue_reports] == [0, 2]
    for residue_report in residue_reports:
        summary = residue_report["summary"]
        assert isinstance(summary, dict)
        assert summary["accepted"] >= 1
        assert summary["candidates"] >= summary["accepted"]
    assert residue_report["selected_records"] >= 5


def test_support_grid_mining_rediscovers_basic_residues() -> None:
    records = _known_mod3_solution_bank_records()

    report = mine_branch_candidate_grid(
        records,
        input_data="inline",
        modulus=3,
        residues=(0, 2),
        options=BranchMiningOptions(
            search_mode="support",
            formula_candidates_per_position=3,
            max_formula_trials_per_position=50,
            max_candidate_combinations=100,
        ),
    )

    assert report["accepted_candidate_count"] == 2
    assert report["options"]["search_mode"] == "support"
    residue_reports = report["residue_reports"]
    assert isinstance(residue_reports, list)
    assert [item["search"]["outcome"] for item in residue_reports] == [
        "accepted",
        "accepted",
    ]
    assert [item["summary"]["accepted"] for item in residue_reports] == [1, 1]


def test_support_grid_mining_is_deterministic() -> None:
    records = _known_mod3_solution_bank_records()
    options = BranchMiningOptions(
        search_mode="support",
        formula_candidates_per_position=3,
        max_formula_trials_per_position=50,
        max_candidate_combinations=100,
    )

    first = mine_branch_candidate_grid(
        records,
        input_data="inline",
        modulus=3,
        residues=(0, 2),
        options=options,
    )
    second = mine_branch_candidate_grid(
        records,
        input_data="inline",
        modulus=3,
        residues=(0, 2),
        options=options,
    )

    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_grid_mining_reports_coverage_delta_from_accepted_candidates(
    workspace_tmp_path: Path,
) -> None:
    records, bank_path = _generated_bank_records(workspace_tmp_path)

    report = mine_branch_candidate_grid(
        records,
        input_data=str(bank_path),
        modulus=3,
        residues=(0, 2),
        base_certificates=[],
        coverage_modulus=3,
    )

    assert report["accepted_candidate_count"] >= 2
    assert report["coverage_delta"] == {
        "modulus": 3,
        "base_covered": [],
        "new_covered": [0, 2],
        "newly_covered": [0, 2],
        "still_uncovered": [1],
    }


def test_support_grid_mining_coverage_delta_ignores_no_candidate() -> None:
    records = [
        SolutionBankRecord(n=7, solutions=((2, 15, 210),), checked=True),
        SolutionBankRecord(n=13, solutions=((4, 18, 468),), checked=True),
        SolutionBankRecord(n=19, solutions=((5, 96, 9120),), checked=True),
    ]

    report = mine_branch_candidate_grid(
        records,
        input_data="inline",
        modulus=6,
        residues=(1,),
        options=BranchMiningOptions(
            search_mode="support",
            max_degree=1,
            min_samples=3,
            formula_candidates_per_position=3,
            max_formula_trials_per_position=50,
            max_candidate_combinations=100,
        ),
        base_certificates=[],
        coverage_modulus=6,
    )

    residue_report = report["residue_reports"][0]
    assert report["accepted_candidate_count"] == 0
    assert residue_report["search"]["outcome"] == "no_candidate"
    assert report["coverage_delta"] == {
        "modulus": 6,
        "base_covered": [],
        "new_covered": [],
        "newly_covered": [],
        "still_uncovered": [0, 1, 2, 3, 4, 5],
    }


def test_grid_mining_preserves_residue_order_with_needs_review() -> None:
    records = [
        SolutionBankRecord(n=5, solutions=((2, 5, 10),), checked=True),
        SolutionBankRecord(n=11, solutions=((4, 11, 44),), checked=True),
    ]

    report = mine_branch_candidate_grid(
        records,
        input_data="inline",
        modulus=6,
        residues=(5, 1),
        options=BranchMiningOptions(min_samples=3),
    )

    residue_reports = report["residue_reports"]
    assert isinstance(residue_reports, list)
    assert [item["residue"] for item in residue_reports] == [5, 1]
    assert report["accepted_candidate_count"] == 0
    assert residue_reports[0]["summary"] == {
        "candidates": 1,
        "accepted": 0,
        "rejected": 0,
        "needs_review": 1,
    }
    assert residue_reports[1]["summary"] == {
        "candidates": 0,
        "accepted": 0,
        "rejected": 0,
        "needs_review": 0,
    }


def test_grid_mining_coverage_delta_ignores_needs_review_candidates() -> None:
    records = [
        SolutionBankRecord(n=5, solutions=((2, 5, 10),), checked=True),
        SolutionBankRecord(n=11, solutions=((4, 11, 44),), checked=True),
    ]

    report = mine_branch_candidate_grid(
        records,
        input_data="inline",
        modulus=6,
        residues=(5,),
        options=BranchMiningOptions(min_samples=3),
        base_certificates=[],
        coverage_modulus=6,
    )

    assert report["accepted_candidate_count"] == 0
    assert report["coverage_delta"] == {
        "modulus": 6,
        "base_covered": [],
        "new_covered": [],
        "newly_covered": [],
        "still_uncovered": [0, 1, 2, 3, 4, 5],
    }


def test_generate_bank_and_mine_bank_grid_cli(workspace_tmp_path: Path) -> None:
    bank_path = workspace_tmp_path / "bank_30.jsonl"
    report_path = workspace_tmp_path / "grid_mod3.json"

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
            "mine-bank-grid",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--residues",
            "2,0,2",
            "--out",
            str(report_path),
        ]
    )

    assert generate_exit == 0
    assert mine_exit == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["source"] == "branch_pattern_grid"
    assert report["residues"] == [2, 0]
    assert report["options"] == {
        "formula_candidates_per_position": 12,
        "max_anchor_records": 6,
        "max_anchor_solutions_per_record": 100,
        "max_candidate_combinations": 5000,
        "max_candidates": 100,
        "max_coeff_height": 10000,
        "max_degree": 2,
        "max_formula_trials_per_position": 1000,
        "min_samples": 5,
        "search_mode": "strict",
    }
    assert [item["residue"] for item in report["residue_reports"]] == [2, 0]
    assert report["coverage_delta"] is None
    assert report["accepted_candidate_count"] >= 2


def test_mine_bank_grid_cli_rejects_unpaired_coverage_args(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(
        [
            "mine-bank-grid",
            "--data",
            "missing.jsonl",
            "--modulus",
            "3",
            "--residues",
            "0",
            "--out",
            "temp/unused.json",
            "--base-certs",
            "certificates/basic.json",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "--base-certs and --coverage-modulus" in captured.err
    assert "Traceback" not in captured.err


def test_mine_bank_grid_cli_rejects_invalid_residues_without_traceback(
    workspace_tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, bank_path = _generated_bank_records(workspace_tmp_path)
    report_path = workspace_tmp_path / "invalid_residue.json"

    exit_code = main(
        [
            "mine-bank-grid",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--residues",
            "0,a",
            "--out",
            str(report_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "invalid residue token" in captured.err
    assert "Traceback" not in captured.err
    assert not report_path.exists()


def test_mine_bank_grid_cli_rejects_invalid_options_without_traceback(
    workspace_tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, bank_path = _generated_bank_records(workspace_tmp_path)
    report_path = workspace_tmp_path / "invalid_options.json"

    exit_code = main(
        [
            "mine-bank-grid",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--residues",
            "0",
            "--out",
            str(report_path),
            "--max-degree",
            "-1",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "max_degree must be a nonnegative integer" in captured.err
    assert "Traceback" not in captured.err
    assert not report_path.exists()


def test_mine_bank_grid_cli_support_exports_only_accepted_certificates(
    workspace_tmp_path: Path,
) -> None:
    bank_path = workspace_tmp_path / "known_mod3_bank.jsonl"
    report_path = workspace_tmp_path / "support_grid.json"
    certs_path = workspace_tmp_path / "accepted_certs.json"
    _write_known_mod3_solution_bank(bank_path)

    exit_code = main(
        [
            "mine-bank-grid",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--residues",
            "0,2",
            "--search-mode",
            "support",
            "--formula-candidates-per-position",
            "3",
            "--max-formula-trials-per-position",
            "50",
            "--max-candidate-combinations",
            "100",
            "--out",
            str(report_path),
            "--accepted-certs-out",
            str(certs_path),
        ]
    )

    assert exit_code == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    cert_payload = json.loads(certs_path.read_text(encoding="utf-8"))
    assert report["options"]["search_mode"] == "support"
    assert report["accepted_candidate_count"] == 2
    assert len(cert_payload["certificates"]) == 2
    for certificate in load_certificates(str(certs_path)):
        assert verify_certificate(certificate).accepted


def test_mine_bank_grid_cli_rejects_invalid_support_budget_without_traceback(
    workspace_tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bank_path = workspace_tmp_path / "known_mod3_bank.jsonl"
    report_path = workspace_tmp_path / "invalid_budget.json"
    _write_known_mod3_solution_bank(bank_path)

    exit_code = main(
        [
            "mine-bank-grid",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--residues",
            "0",
            "--search-mode",
            "support",
            "--formula-candidates-per-position",
            "0",
            "--out",
            str(report_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "formula_candidates_per_position must be a positive integer" in captured.err
    assert "Traceback" not in captured.err
    assert not report_path.exists()


def _generated_bank_records(
    path: Path,
) -> tuple[list[SolutionBankRecord], Path]:
    bank_path = path / "bank_30.jsonl"
    generate_solution_bank(30, bank_path, max_solutions=100)
    return load_solution_bank_records(bank_path), bank_path


def _known_mod3_solution_bank_records() -> list[SolutionBankRecord]:
    return [
        SolutionBankRecord(n=3, solutions=((1, 4, 12),), checked=True),
        SolutionBankRecord(n=6, solutions=((2, 7, 42),), checked=True),
        SolutionBankRecord(n=9, solutions=((3, 10, 90),), checked=True),
        SolutionBankRecord(n=12, solutions=((4, 13, 156),), checked=True),
        SolutionBankRecord(n=15, solutions=((5, 16, 240),), checked=True),
        SolutionBankRecord(n=5, solutions=((2, 5, 10),), checked=True),
        SolutionBankRecord(n=8, solutions=((3, 8, 24),), checked=True),
        SolutionBankRecord(n=11, solutions=((4, 11, 44),), checked=True),
        SolutionBankRecord(n=14, solutions=((5, 14, 70),), checked=True),
        SolutionBankRecord(n=17, solutions=((6, 17, 102),), checked=True),
    ]


def _write_known_mod3_solution_bank(path: Path) -> None:
    records = []
    for record in _known_mod3_solution_bank_records():
        records.append(
            {
                "n": record.n,
                "solutions": [list(terms) for terms in record.solutions],
                "solution_count": len(record.solutions),
                "checked": record.checked,
            }
        )
    path.write_text(
        "\n".join(json.dumps(record, sort_keys=True) for record in records) + "\n",
        encoding="utf-8",
    )
