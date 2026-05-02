from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest
import sympy as sp

from es.candidates import (
    CandidateReport,
    candidate_report_to_dict,
    candidate_to_certificate,
    mining_report_to_dict,
)
from es.certs import verify_certificate
from es.cli import main
from es.patterns import (
    SolutionRecord,
    filter_records,
    fit_polynomial_formula,
    group_by_residue,
    load_solution_records,
    mine_candidate_for_residue,
)


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-patterns-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_load_solution_records_accepts_and_reverifies_jsonl(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "solutions.jsonl"
    _write_jsonl(
        input_path,
        [
            {"n": 5, "terms": [10, 2, 5], "checked": True, "is_prime": True},
            {"n": 7, "terms": None, "checked": False, "is_prime": True},
        ],
    )

    records = load_solution_records(input_path)

    assert records == [
        SolutionRecord(n=5, terms=(2, 5, 10), checked=True, is_prime=True),
        SolutionRecord(n=7, terms=None, checked=False, is_prime=True),
    ]


def test_load_solution_records_rejects_bad_checked_record(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "bad_solutions.jsonl"
    _write_jsonl(
        input_path,
        [{"n": 5, "terms": [2, 5, 11], "checked": True, "is_prime": True}],
    )

    with pytest.raises(ValueError, match="terms do not verify"):
        load_solution_records(input_path)


def test_load_solution_records_rejects_checked_record_without_terms(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "missing_terms.jsonl"
    _write_jsonl(
        input_path,
        [{"n": 7, "terms": None, "checked": True, "is_prime": True}],
    )

    with pytest.raises(ValueError, match="checked records must include terms"):
        load_solution_records(input_path)


def test_load_solution_records_rejects_bad_unchecked_terms(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "bad_unchecked_solutions.jsonl"
    _write_jsonl(
        input_path,
        [{"n": 5, "terms": [2, 5, 11], "checked": False, "is_prime": True}],
    )

    with pytest.raises(ValueError, match="terms do not verify"):
        load_solution_records(input_path)


def test_filter_records_primes_only_selects_prime_records() -> None:
    records = [
        SolutionRecord(n=5, terms=(2, 5, 10), checked=True, is_prime=True),
        SolutionRecord(n=8, terms=(3, 8, 24), checked=True, is_prime=False),
        SolutionRecord(n=11, terms=(4, 11, 44), checked=True, is_prime=True),
        SolutionRecord(n=17, terms=None, checked=False, is_prime=True),
    ]

    selected = filter_records(records, primes_only=True)

    assert [record.n for record in selected] == [5, 11]


def test_group_by_residue_groups_small_records() -> None:
    records = [
        SolutionRecord(n=5, terms=(2, 5, 10), checked=True),
        SolutionRecord(n=8, terms=(3, 8, 24), checked=True),
        SolutionRecord(n=11, terms=(4, 11, 44), checked=True),
    ]

    groups = group_by_residue(records, 3)

    assert groups[0] == []
    assert [record.n for record in groups[1]] == []
    assert [record.n for record in groups[2]] == [5, 8, 11]


@pytest.mark.parametrize(
    ("points", "expected"),
    [
        ([(3, 3), (4, 4), (5, 5)], "n"),
        ([(4, 2), (6, 3), (8, 4)], "n/2"),
        ([(4, 3), (6, 4), (8, 5)], "n/2 + 1"),
        ([(5, 2), (8, 3), (11, 4), (14, 5)], "(n + 1)/3"),
        ([(5, 10), (8, 24), (11, 44), (14, 70)], "n*(n + 1)/3"),
    ],
)
def test_fit_polynomial_formula_recovers_exact_formulas(
    points: list[tuple[int, int]],
    expected: str,
) -> None:
    expr = fit_polynomial_formula(points, max_degree=2)

    assert expr is not None
    n_symbol = sp.Symbol("n")
    assert sp.simplify(expr - sp.sympify(expected, locals={"n": n_symbol})) == 0


def test_miner_recovers_and_accepts_known_basic_pattern() -> None:
    records = _known_mod_3_eq_2_records()

    candidate = mine_candidate_for_residue(
        records,
        modulus=3,
        residue=2,
        min_samples=5,
    )

    assert candidate is not None
    assert candidate.status == "accepted"
    assert candidate.sample_count == 6
    certificate = candidate_to_certificate(candidate)
    assert verify_certificate(certificate).accepted


def test_candidate_to_certificate_rejects_unaccepted_by_default() -> None:
    candidate = CandidateReport(
        name="debug_candidate",
        modulus=3,
        residues=(2,),
        min_n=5,
        terms=("n", "(n + 1)/3", "n*(n + 1)/3"),
        status="needs_review",
        verification_status="needs_review",
        verification_reasons=("debug only",),
        sample_count=3,
        samples=(5, 11, 17),
    )

    with pytest.raises(ValueError, match="candidate must be accepted"):
        candidate_to_certificate(candidate)


def test_candidate_to_certificate_can_allow_debug_conversion() -> None:
    candidate = CandidateReport(
        name="debug_candidate",
        modulus=3,
        residues=(2,),
        min_n=5,
        terms=("n", "(n + 1)/3", "n*(n + 1)/3"),
        status="needs_review",
        verification_status="needs_review",
        verification_reasons=("debug only",),
        sample_count=3,
        samples=(5, 11, 17),
    )

    certificate = candidate_to_certificate(candidate, require_accepted=False)

    assert certificate.name == "debug_candidate"
    assert certificate.terms == ("n", "(n + 1)/3", "n*(n + 1)/3")


def test_miner_does_not_accept_sample_only_fake_pattern() -> None:
    records = [
        SolutionRecord(n=15, terms=(6, 15, 30), checked=True),
        SolutionRecord(n=45, terms=(20, 45, 60), checked=True),
        SolutionRecord(n=90, terms=(42, 90, 105), checked=True),
    ]

    candidate = mine_candidate_for_residue(
        records,
        modulus=15,
        residue=0,
        min_samples=3,
    )

    assert candidate is not None
    assert candidate.status in {"rejected", "needs_review"}
    assert candidate.status != "accepted"


def test_candidate_json_report_is_valid_json() -> None:
    candidate = mine_candidate_for_residue(
        _known_mod_3_eq_2_records(),
        modulus=3,
        residue=2,
    )
    assert candidate is not None

    report = mining_report_to_dict(
        input_data="synthetic.jsonl",
        input_records=6,
        selected_records=6,
        modulus=3,
        residue=2,
        candidates=[candidate],
    )
    decoded = json.loads(json.dumps(report, allow_nan=False))

    assert decoded["candidates"][0]["status"] == "accepted"
    assert decoded["candidates"][0]["verification"]["status"] == "accepted"
    assert decoded["options"] == {
        "primes_only": False,
        "min_samples": 5,
        "max_degree": 2,
        "max_coeff_height": 10000,
    }


def test_candidate_dict_contains_status_fields() -> None:
    candidate = mine_candidate_for_residue(
        _known_mod_3_eq_2_records(),
        modulus=3,
        residue=2,
    )
    assert candidate is not None

    encoded = candidate_report_to_dict(candidate)

    assert encoded["status"] == "accepted"
    assert encoded["verification"]["status"] == "accepted"


def test_mine_patterns_cli_writes_report(workspace_tmp_path: Path) -> None:
    data_path = workspace_tmp_path / "synthetic.jsonl"
    output_path = workspace_tmp_path / "candidate.json"
    _write_jsonl(
        data_path,
        [
            {
                "n": record.n,
                "terms": list(record.terms or ()),
                "checked": record.checked,
                "is_prime": record.is_prime,
            }
            for record in _known_mod_3_eq_2_records()
        ],
    )

    exit_code = main(
        [
            "mine-patterns",
            "--data",
            str(data_path),
            "--modulus",
            "3",
            "--residue",
            "2",
            "--out",
            str(output_path),
        ]
    )

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["candidates"][0]["status"] == "accepted"
    assert report["options"]["min_samples"] == 5
    assert report["options"]["max_degree"] == 2
    assert report["options"]["max_coeff_height"] == 10000


def test_existing_mine_patterns_still_accepts_legacy_dataset(
    workspace_tmp_path: Path,
) -> None:
    data_path = workspace_tmp_path / "legacy_terms.jsonl"
    output_path = workspace_tmp_path / "legacy_candidate.json"
    _write_jsonl(
        data_path,
        [
            {
                "n": record.n,
                "terms": list(record.terms or ()),
                "checked": record.checked,
            }
            for record in _known_mod_3_eq_2_records()
        ],
    )

    exit_code = main(
        [
            "mine-patterns",
            "--data",
            str(data_path),
            "--modulus",
            "3",
            "--residue",
            "2",
            "--out",
            str(output_path),
        ]
    )

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["candidates"][0]["status"] == "accepted"


def test_mine_patterns_cli_primes_only_writes_filtered_report(
    workspace_tmp_path: Path,
) -> None:
    data_path = workspace_tmp_path / "synthetic_with_primes.jsonl"
    output_path = workspace_tmp_path / "prime_candidate.json"
    _write_jsonl(
        data_path,
        [
            {
                "n": record.n,
                "terms": list(record.terms or ()),
                "checked": record.checked,
                "is_prime": record.n in {5, 11, 17},
            }
            for record in _known_mod_3_eq_2_records()
        ],
    )

    exit_code = main(
        [
            "mine-patterns",
            "--data",
            str(data_path),
            "--modulus",
            "3",
            "--residue",
            "2",
            "--out",
            str(output_path),
            "--primes-only",
            "--min-samples",
            "3",
        ]
    )

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["selected_records"] == 3
    assert report["options"]["primes_only"] is True
    assert report["options"]["min_samples"] == 3
    assert report["candidates"][0]["sample_count"] == 3
    assert report["candidates"][0]["status"] == "accepted"


def _known_mod_3_eq_2_records() -> list[SolutionRecord]:
    records: list[SolutionRecord] = []
    for n_value in [5, 8, 11, 14, 17, 20]:
        records.append(
            SolutionRecord(
                n=n_value,
                terms=((n_value + 1) // 3, n_value, n_value * (n_value + 1) // 3),
                checked=True,
                is_prime=None,
            )
        )
    return records


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.write_text(
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )
