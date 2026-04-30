from collections.abc import Iterator
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from es.cli import main
from es.core import verify_triple
from es.data import generate_solutions


@pytest.fixture
def workspace_tmp_path() -> Iterator[Path]:
    path = Path("temp") / f"pytest-data-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _assert_record_is_consistent(record: dict[str, object]) -> None:
    n = record["n"]
    assert type(n) is int
    assert record["method"] == "divisor_solver"
    assert record["n_mod_3"] == n % 3
    assert record["n_mod_6"] == n % 6
    assert record["n_mod_840"] == n % 840

    terms = record["terms"]
    if terms is None:
        assert record["checked"] is False
        return

    assert isinstance(terms, list)
    assert len(terms) == 3
    assert all(type(term) is int for term in terms)

    triple = tuple(terms)
    assert record["checked"] is True
    assert verify_triple(n, triple)


def test_generate_solutions_writes_valid_consistent_jsonl(workspace_tmp_path: Path) -> None:
    output_path = workspace_tmp_path / "solutions.jsonl"

    generate_solutions(30, output_path)

    assert output_path.read_text(encoding="utf-8").endswith("\n")
    records = _read_jsonl(output_path)
    assert [record["n"] for record in records] == list(range(3, 31))
    for record in records:
        _assert_record_is_consistent(record)


def test_generate_solutions_primes_only(workspace_tmp_path: Path) -> None:
    output_path = workspace_tmp_path / "prime_solutions.jsonl"

    generate_solutions(30, output_path, primes_only=True)

    records = _read_jsonl(output_path)
    assert [record["n"] for record in records] == [3, 5, 7, 11, 13, 17, 19, 23, 29]
    for record in records:
        assert record["is_prime"] is True
        _assert_record_is_consistent(record)


def test_generate_cli_primes_only(workspace_tmp_path: Path) -> None:
    output_path = workspace_tmp_path / "cli_prime_solutions.jsonl"

    exit_code = main(
        ["generate", "--limit", "20", "--out", str(output_path), "--primes-only"]
    )

    assert exit_code == 0
    records = _read_jsonl(output_path)
    assert [record["n"] for record in records] == [3, 5, 7, 11, 13, 17, 19]
