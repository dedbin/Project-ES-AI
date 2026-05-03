from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from es.cli import main
from es.certs import Certificate, load_certificates
from es.grid_mining import BranchMiningOptions
from es.novelty import (
    NOVELTY_STATUS_BOUNDED_LIFT,
    NOVELTY_STATUS_DUPLICATE,
    NOVELTY_STATUS_NEW,
    NOVELTY_STATUS_REFINEMENT,
    NOVELTY_STATUS_UNKNOWN,
    classify_certificate_bank,
)
from es.novelty_search import run_checkpointed_novelty_search


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-novelty-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_duplicate_certificate_is_classified_after_term_permutation() -> None:
    base = load_certificates("certificates/basic.json")
    candidate = Certificate(
        name="duplicate_even_terms_permuted",
        modulus=2,
        residues=(0,),
        min_n=4,
        terms=("(n/2) * (n/2 + 1)", "n/2 + 1", "n/2"),
    )

    report = classify_certificate_bank(
        base,
        [candidate],
        lift_bound=120,
        coverage_modulus=6,
    )

    candidate_report = report["candidate_reports"][0]
    assert candidate_report["accepted"] is True
    assert candidate_report["novelty_status"] == NOVELTY_STATUS_DUPLICATE
    assert candidate_report["newly_covered"] == []


def test_residue_refinement_is_classified_with_same_terms() -> None:
    base = load_certificates("certificates/basic.json")
    candidate = Certificate(
        name="mod6_refinement_of_n_mod_3_eq_2",
        modulus=6,
        residues=(5,),
        min_n=5,
        terms=("n", "(n + 1)/3", "n * (n + 1)/3"),
    )

    report = classify_certificate_bank(
        base,
        [candidate],
        lift_bound=120,
        coverage_modulus=6,
    )

    candidate_report = report["candidate_reports"][0]
    assert candidate_report["accepted"] is True
    assert candidate_report["novelty_status"] == NOVELTY_STATUS_REFINEMENT
    assert candidate_report["newly_covered"] == []


def test_discovered_multiple_5_certificate_is_bounded_lift() -> None:
    report = classify_certificate_bank(
        load_certificates("certificates/basic.json"),
        load_certificates("certificates/discovered.json"),
        lift_bound=120,
        coverage_modulus=30,
    )

    candidate_report = report["candidate_reports"][0]
    witness = candidate_report["equivalence_witness"]
    assert candidate_report["accepted"] is True
    assert candidate_report["novelty_status"] == NOVELTY_STATUS_BOUNDED_LIFT
    assert candidate_report["is_novelty_result"] is False
    assert report["novelty_candidate_count"] == 0
    assert isinstance(witness, dict)
    assert witness["multiplier"] == 5


def test_rejected_certificate_is_not_classified_as_new() -> None:
    candidate = Certificate(
        name="false_identity",
        modulus=6,
        residues=(1,),
        min_n=7,
        terms=("n", "n + 1", "n + 2"),
    )

    report = classify_certificate_bank(
        load_certificates("certificates/basic.json"),
        [candidate],
        lift_bound=120,
        coverage_modulus=6,
    )

    candidate_report = report["candidate_reports"][0]
    assert candidate_report["accepted"] is False
    assert candidate_report["novelty_status"] == NOVELTY_STATUS_UNKNOWN
    assert candidate_report["newly_covered"] == []


def test_accepted_uncovered_certificate_is_new_against_empty_base() -> None:
    candidate = load_certificates("certificates/basic.json")[0]

    report = classify_certificate_bank(
        [],
        [candidate],
        lift_bound=120,
        coverage_modulus=6,
    )

    candidate_report = report["candidate_reports"][0]
    assert candidate_report["novelty_status"] == NOVELTY_STATUS_NEW
    assert candidate_report["newly_covered"] == [0, 2, 4]
    assert candidate_report["is_novelty_result"] is True


def test_classify_certs_cli_accepts_multiple_base_paths(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(
        [
            "classify-certs",
            "--base",
            "certificates/basic.json",
            "--base",
            "certificates/discovered.json",
            "--path",
            "certificates/discovered.json",
            "--lift-bound",
            "120",
            "--coverage-modulus",
            "840",
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == 0
    assert payload["base_paths"] == [
        "certificates/basic.json",
        "certificates/discovered.json",
    ]
    assert payload["candidate_certificate_count"] == 1
    assert payload["accepted"] is True
    assert payload["newly_covered"] == []


def test_classify_certs_cli_rejects_invalid_file_without_traceback(
    workspace_tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    invalid_path = workspace_tmp_path / "invalid.json"
    invalid_path.write_text("{not-json", encoding="utf-8")

    exit_code = main(
        [
            "classify-certs",
            "--base",
            "certificates/basic.json",
            "--path",
            str(invalid_path),
            "--coverage-modulus",
            "6",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "Traceback" not in captured.err


def test_classify_certs_cli_output_is_deterministic(
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = [
        "classify-certs",
        "--base",
        "certificates/basic.json",
        "--path",
        "certificates/discovered.json",
        "--lift-bound",
        "120",
        "--coverage-modulus",
        "30",
    ]

    first_exit = main(args)
    first = capsys.readouterr().out
    second_exit = main(args)
    second = capsys.readouterr().out

    assert first_exit == 0
    assert second_exit == 0
    assert first == second


def test_novelty_search_cli_emits_progress_to_stderr(
    workspace_tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bank_path = workspace_tmp_path / "known_mod3_bank.jsonl"
    report_path = workspace_tmp_path / "novelty_report.json"
    checkpoint_path = workspace_tmp_path / "novelty_checkpoint.json"
    accepted_path = workspace_tmp_path / "novelty_candidates.json"
    _write_known_mod3_solution_bank(bank_path)

    exit_code = main(
        [
            "novelty-search",
            "--data",
            str(bank_path),
            "--modulus",
            "3",
            "--base",
            "certificates/basic.json",
            "--residues",
            "0",
            "--coverage-modulus",
            "3",
            "--lift-bound",
            "30",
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
            "--checkpoint",
            str(checkpoint_path),
            "--accepted-certs-out",
            str(accepted_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "[novelty-search] loading data:" in captured.err
    assert "[novelty-search] target residues: 1;" in captured.err
    assert "[novelty-search] residue 1/1 start: 0" in captured.err
    assert "[novelty-search] support residue 0: position 1/3" in captured.err
    assert "[novelty-search] residue 1/1 done: 0;" in captured.err
    assert "[novelty-search] finished: status=complete;" in captured.err
    assert "input records: 10" in captured.out

    report = json.loads(report_path.read_text(encoding="utf-8"))
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    assert report["status"] == "complete"
    assert checkpoint["processed_residues"] == [0]


def test_family_aware_novelty_search_prunes_residues_after_broad_family(
    workspace_tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "es.novelty_search.mine_branch_candidate_grid",
        _fake_even_family_grid_report,
    )

    state = run_checkpointed_novelty_search(
        [],
        input_data="mock.jsonl",
        modulus=4,
        base_certificates=[],
        coverage_modulus=4,
        lift_bound=30,
        options=BranchMiningOptions(search_mode="support"),
        out_path=str(workspace_tmp_path / "family_report.json"),
        checkpoint_path=str(workspace_tmp_path / "family_checkpoint.json"),
        accepted_certs_out=str(workspace_tmp_path / "family_certs.json"),
        residues=(0, 2),
        family_aware=True,
    )

    accepted = state["accepted_certificates"]
    assert state["processed_residues"] == [0]
    assert state["remaining_residues"] == []
    assert isinstance(accepted, list)
    assert len(accepted) == 1
    assert accepted[0]["modulus"] == 2
    assert accepted[0]["residues"] == [0]


def test_non_family_aware_novelty_search_keeps_raw_per_residue_behavior(
    workspace_tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "es.novelty_search.mine_branch_candidate_grid",
        _fake_even_family_grid_report,
    )

    state = run_checkpointed_novelty_search(
        [],
        input_data="mock.jsonl",
        modulus=4,
        base_certificates=[],
        coverage_modulus=4,
        lift_bound=30,
        options=BranchMiningOptions(search_mode="support"),
        out_path=str(workspace_tmp_path / "raw_report.json"),
        checkpoint_path=str(workspace_tmp_path / "raw_checkpoint.json"),
        accepted_certs_out=str(workspace_tmp_path / "raw_certs.json"),
        residues=(0, 2),
        family_aware=False,
    )

    accepted = state["accepted_certificates"]
    assert state["processed_residues"] == [0, 2]
    assert state["remaining_residues"] == []
    assert isinstance(accepted, list)
    assert len(accepted) == 2
    assert [item["modulus"] for item in accepted] == [4, 4]


def _write_known_mod3_solution_bank(path: Path) -> None:
    records = [
        {"n": 3, "solutions": [[1, 4, 12]], "solution_count": 1, "checked": True},
        {"n": 6, "solutions": [[2, 7, 42]], "solution_count": 1, "checked": True},
        {"n": 9, "solutions": [[3, 10, 90]], "solution_count": 1, "checked": True},
        {"n": 12, "solutions": [[4, 13, 156]], "solution_count": 1, "checked": True},
        {"n": 15, "solutions": [[5, 16, 240]], "solution_count": 1, "checked": True},
        {"n": 5, "solutions": [[2, 5, 10]], "solution_count": 1, "checked": True},
        {"n": 8, "solutions": [[3, 8, 24]], "solution_count": 1, "checked": True},
        {"n": 11, "solutions": [[4, 11, 44]], "solution_count": 1, "checked": True},
        {"n": 14, "solutions": [[5, 14, 70]], "solution_count": 1, "checked": True},
        {"n": 17, "solutions": [[6, 17, 102]], "solution_count": 1, "checked": True},
    ]
    path.write_text(
        "\n".join(json.dumps(record, sort_keys=True) for record in records) + "\n",
        encoding="utf-8",
    )


def _fake_even_family_grid_report(
    records: object,
    *,
    input_data: str,
    modulus: int,
    residues: tuple[int, ...],
    options: BranchMiningOptions,
    base_certificates: object = None,
    coverage_modulus: int | None = None,
    progress: object = None,
) -> dict[str, object]:
    del records, options, base_certificates, coverage_modulus, progress
    residue = residues[0]
    candidate = {
        "name": f"raw_even_mod_{modulus}_residue_{residue}",
        "modulus": modulus,
        "residues": [residue],
        "min_n": 4,
        "terms": ["n/2", "n/2 + 1", "(n/2) * (n/2 + 1)"],
        "status": "accepted",
        "verification": {
            "status": "accepted",
            "reason": "passed symbolic certificate verification",
            "reasons": [],
        },
        "sample_count": 5,
        "samples": [4, 6, 8, 10, 12],
        "support_count": 5,
        "diagnostics": [],
    }
    return {
        "version": 1,
        "source": "branch_pattern_grid",
        "input_data": input_data,
        "input_records": 0,
        "modulus": modulus,
        "residues": [residue],
        "options": {},
        "residue_reports": [
            {
                "residue": residue,
                "selected_records": 0,
                "summary": {
                    "candidates": 1,
                    "accepted": 1,
                    "rejected": 0,
                    "needs_review": 0,
                },
                "candidates": [candidate],
                "search": {"mode": "support", "outcome": "accepted"},
            }
        ],
        "accepted_candidate_count": 1,
        "coverage_delta": None,
        "notes": [],
    }
