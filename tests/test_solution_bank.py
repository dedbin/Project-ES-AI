from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from es.core import verify_triple
from es.data import generate_solution_bank
from es.bank import SolutionBankRecord, load_solution_bank_records


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-bank-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def test_generate_solution_bank_writes_valid_jsonl(workspace_tmp_path: Path) -> None:
    output_path = workspace_tmp_path / "bank.jsonl"

    generate_solution_bank(30, output_path, max_solutions=100)

    assert output_path.read_text(encoding="utf-8").endswith("\n")
    records = _read_jsonl(output_path)
    assert [record["n"] for record in records] == list(range(3, 31))
    for record in records:
        _assert_bank_record_is_consistent(record, solver_cap=100)


def test_load_solution_bank_records_revalidates_generated_bank(
    workspace_tmp_path: Path,
) -> None:
    output_path = workspace_tmp_path / "bank.jsonl"
    generate_solution_bank(20, output_path, max_solutions=50)

    records = load_solution_bank_records(output_path)

    assert all(isinstance(record, SolutionBankRecord) for record in records)
    assert [record.n for record in records] == list(range(3, 21))
    for record in records:
        assert record.checked is True
        assert record.solver_cap == 50
        assert record.solutions
        assert len(record.solutions) == len(set(record.solutions))
        for terms in record.solutions:
            assert verify_triple(record.n, terms)


def test_generate_solution_bank_primes_only(workspace_tmp_path: Path) -> None:
    output_path = workspace_tmp_path / "prime_bank.jsonl"

    generate_solution_bank(30, output_path, max_solutions=100, primes_only=True)

    records = _read_jsonl(output_path)
    assert [record["n"] for record in records] == [3, 5, 7, 11, 13, 17, 19, 23, 29]
    for record in records:
        assert record["is_prime"] is True
        _assert_bank_record_is_consistent(record, solver_cap=100)


def test_load_solution_bank_records_accepts_legacy_terms_schema(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "legacy.jsonl"
    _write_jsonl(
        input_path,
        [{"n": 5, "terms": [10, 2, 5], "checked": True, "is_prime": True}],
    )

    records = load_solution_bank_records(input_path)

    assert records == [
        SolutionBankRecord(
            n=5,
            solutions=((2, 5, 10),),
            checked=True,
            is_prime=True,
        )
    ]


def test_solution_bank_loader_rejects_invalid_triple(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "bad_triple.jsonl"
    _write_jsonl(
        input_path,
        [
            {
                "n": 5,
                "solutions": [[2, 5, 11]],
                "solution_count": 1,
                "checked": True,
            }
        ],
    )

    with pytest.raises(ValueError, match="does not verify"):
        load_solution_bank_records(input_path)


def test_solution_bank_loader_rejects_duplicates(workspace_tmp_path: Path) -> None:
    input_path = workspace_tmp_path / "duplicates.jsonl"
    _write_jsonl(
        input_path,
        [
            {
                "n": 5,
                "solutions": [[2, 5, 10], [2, 5, 10]],
                "solution_count": 2,
                "checked": True,
            }
        ],
    )

    with pytest.raises(ValueError, match="duplicate solution"):
        load_solution_bank_records(input_path)


def test_solution_bank_loader_rejects_unsorted_new_schema_terms(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "unsorted_solution.jsonl"
    _write_jsonl(
        input_path,
        [
            {
                "n": 5,
                "solutions": [[10, 2, 5]],
                "solution_count": 1,
                "checked": True,
            }
        ],
    )

    with pytest.raises(ValueError, match="strictly sorted"):
        load_solution_bank_records(input_path)


def test_solution_bank_loader_rejects_checked_empty_solutions(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "empty_checked.jsonl"
    _write_jsonl(
        input_path,
        [{"n": 7, "solutions": [], "solution_count": 0, "checked": True}],
    )

    with pytest.raises(ValueError, match="checked records must include solutions"):
        load_solution_bank_records(input_path)


def test_solution_bank_loader_rejects_bad_solution_count(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "bad_count.jsonl"
    _write_jsonl(
        input_path,
        [
            {
                "n": 5,
                "solutions": [[2, 5, 10]],
                "solution_count": 2,
                "checked": True,
            }
        ],
    )

    with pytest.raises(ValueError, match="invalid solution_count"):
        load_solution_bank_records(input_path)


def test_solution_bank_loader_rejects_non_list_solutions(
    workspace_tmp_path: Path,
) -> None:
    input_path = workspace_tmp_path / "bad_solutions_type.jsonl"
    _write_jsonl(
        input_path,
        [{"n": 5, "solutions": {"x": [2, 5, 10]}, "checked": True}],
    )

    with pytest.raises(ValueError, match="solutions must be a list"):
        load_solution_bank_records(input_path)


def test_solution_bank_loader_rejects_invalid_json(workspace_tmp_path: Path) -> None:
    input_path = workspace_tmp_path / "broken.jsonl"
    input_path.write_text('{"n": 5, "solutions": [}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="invalid JSON"):
        load_solution_bank_records(input_path)


def _assert_bank_record_is_consistent(
    record: dict[str, object],
    *,
    solver_cap: int,
) -> None:
    n = record["n"]
    assert type(n) is int
    assert record["method"] == "divisor_solver"
    assert record["n_mod_3"] == n % 3
    assert record["n_mod_6"] == n % 6
    assert record["n_mod_840"] == n % 840
    assert record["solver_cap"] == solver_cap
    assert type(record["truncated"]) is bool

    solutions = record["solutions"]
    assert isinstance(solutions, list)
    assert record["solution_count"] == len(solutions)
    if len(solutions) < solver_cap:
        assert record["truncated"] is False
    assert len(solutions) == len({tuple(solution) for solution in solutions})
    assert record["checked"] is True

    for solution in solutions:
        assert isinstance(solution, list)
        assert len(solution) == 3
        assert solution == sorted(solution)
        assert verify_triple(n, tuple(solution))


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.write_text(
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )
