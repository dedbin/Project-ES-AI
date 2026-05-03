from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from es.certs import Certificate, verify_certificate
from es.cli import main
from es.curation import (
    CandidateSource,
    curate_certificate_sources,
    reduce_certificate_family,
)
from es.curation_reports import certificate_bank_payload, markdown_report


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-curation-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_mod840_residue13_candidate_reduces_to_mod7_residue6() -> None:
    candidate = _mod7_family_source("raw_mod840_residue13", residue=13)

    reduced, report = reduce_certificate_family(candidate)

    assert report.accepted
    assert reduced.modulus == 7
    assert reduced.residues == (6,)
    assert reduced.min_n == 13
    assert verify_certificate(reduced).accepted


def test_same_reduced_family_from_another_raw_residue_is_deduplicated() -> None:
    result = curate_certificate_sources(
        [],
        [
            CandidateSource(_mod7_family_source("raw_mod840_residue13", residue=13)),
            CandidateSource(_mod7_family_source("raw_mod840_residue20", residue=20)),
        ],
        coverage_modulus=840,
    )

    payload = certificate_bank_payload(result)
    selected = payload["certificates"]

    assert isinstance(selected, list)
    assert len(selected) == 1
    assert len(result.selected_families[0].alternatives) == 1
    assert selected[0]["modulus"] == 7
    assert selected[0]["residues"] == [6]


def test_same_family_keeps_simpler_representative_and_reports_alternative() -> None:
    simple = Certificate(
        name="simple_even",
        modulus=840,
        residues=(0,),
        min_n=840,
        terms=("n/2", "n/2 + 1", "(n/2) * (n/2 + 1)"),
    )
    verbose = Certificate(
        name="verbose_even",
        modulus=840,
        residues=(0,),
        min_n=840,
        terms=("n/2", "(n/2) + 1", "(n/2) * ((n/2) + 1)"),
    )

    result = curate_certificate_sources(
        [],
        [CandidateSource(verbose), CandidateSource(simple)],
        coverage_modulus=840,
    )
    payload = certificate_bank_payload(result)
    report = markdown_report(result, base_paths=[], candidate_path="inline")
    selected = payload["certificates"]

    assert isinstance(selected, list)
    assert len(selected) == 1
    assert "simple_even" in selected[0]["name"]
    assert "verbose_even" in report
    assert len(result.selected_families[0].alternatives) == 1


def test_curate_certs_cli_writes_outputs_that_check_certs_accepts(
    workspace_tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base_path = workspace_tmp_path / "empty_base.json"
    candidates_path = workspace_tmp_path / "candidates.json"
    curated_path = workspace_tmp_path / "curated.json"
    report_path = workspace_tmp_path / "report.md"
    latex_path = workspace_tmp_path / "report.tex"
    frontier_path = workspace_tmp_path / "frontier.json"
    base_path.write_text(
        json.dumps({"version": 1, "certificates": []}) + "\n",
        encoding="utf-8",
    )
    _write_certificate_payload(
        candidates_path,
        [
            _mod7_family_source("raw_mod840_residue13", residue=13),
            _mod7_family_source("raw_mod840_residue20", residue=20),
        ],
    )

    exit_code = main(
        [
            "curate-certs",
            "--base",
            str(base_path),
            "--path",
            str(candidates_path),
            "--coverage-modulus",
            "840",
            "--out",
            str(curated_path),
            "--report",
            str(report_path),
            "--latex",
            str(latex_path),
            "--frontier-out",
            str(frontier_path),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "selected families: 1" in captured.out
    assert curated_path.exists()
    assert report_path.exists()
    assert latex_path.exists()
    assert frontier_path.exists()

    check_exit = main(["check-certs", "--path", str(curated_path)])
    check_output = capsys.readouterr().out

    assert check_exit == 0
    assert "rejected: 0" in check_output


def _mod7_family_source(name: str, *, residue: int) -> Certificate:
    return Certificate(
        name=name,
        modulus=840,
        residues=(residue,),
        min_n=residue,
        terms=("2*(n + 1)/7", "2*n", "2*n*(n + 1)/7"),
    )


def _write_certificate_payload(path: Path, certificates: list[Certificate]) -> None:
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "certificates": [
                    {
                        "name": certificate.name,
                        "modulus": certificate.modulus,
                        "residues": list(certificate.residues),
                        "min_n": certificate.min_n,
                        "terms": list(certificate.terms),
                        "description": certificate.description,
                    }
                    for certificate in certificates
                ],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
