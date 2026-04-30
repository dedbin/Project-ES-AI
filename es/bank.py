"""Solution bank loading for Erdos-Straus records."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from es.core import normalize_terms, verify_triple


@dataclass(frozen=True)
class SolutionBankRecord:
    """One revalidated multi-solution bank record."""

    n: int
    solutions: tuple[tuple[int, int, int], ...]
    checked: bool
    is_prime: bool | None = None
    solver_cap: int | None = None
    truncated: bool | None = None


def load_solution_bank_records(path: str | Path) -> list[SolutionBankRecord]:
    """Load JSONL solution bank records, including legacy one-solution records."""
    records: list[SolutionBankRecord] = []
    input_path = Path(path)

    with input_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                msg = f"{input_path}:{line_number}: invalid JSON: {exc.msg}"
                raise ValueError(msg) from exc

            records.append(_parse_solution_bank_record(raw, input_path, line_number))

    return records


def _parse_solution_bank_record(
    raw: object,
    input_path: Path,
    line_number: int,
) -> SolutionBankRecord:
    if not isinstance(raw, dict):
        msg = f"{input_path}:{line_number}: record must be a JSON object"
        raise ValueError(msg)

    if "n" not in raw:
        msg = f"{input_path}:{line_number}: missing required field(s): n"
        raise ValueError(msg)
    if "checked" not in raw:
        msg = f"{input_path}:{line_number}: missing required field(s): checked"
        raise ValueError(msg)

    n_value = raw["n"]
    if type(n_value) is not int or n_value <= 2:
        msg = f"{input_path}:{line_number}: n must be an integer greater than 2"
        raise ValueError(msg)

    checked_value = raw["checked"]
    if type(checked_value) is not bool:
        msg = f"{input_path}:{line_number}: checked must be a boolean"
        raise ValueError(msg)

    is_prime = _optional_bool(raw.get("is_prime"), "is_prime", input_path, line_number)
    solver_cap = _optional_positive_int(
        raw.get("solver_cap"),
        "solver_cap",
        input_path,
        line_number,
    )
    truncated = _optional_bool(
        raw.get("truncated"),
        "truncated",
        input_path,
        line_number,
    )

    if "solutions" in raw:
        solutions = _parse_solutions(raw["solutions"], n_value, input_path, line_number)
        if "solution_count" in raw:
            solution_count = raw["solution_count"]
            if type(solution_count) is not int or solution_count != len(solutions):
                msg = f"{input_path}:{line_number}: invalid solution_count"
                raise ValueError(msg)
    elif "terms" in raw:
        terms = _parse_terms(raw["terms"], input_path, line_number)
        solutions = () if terms is None else (terms,)
    else:
        msg = f"{input_path}:{line_number}: missing required field(s): solutions"
        raise ValueError(msg)

    if checked_value and not solutions:
        msg = f"{input_path}:{line_number}: checked records must include solutions"
        raise ValueError(msg)

    return SolutionBankRecord(
        n=n_value,
        solutions=solutions,
        checked=checked_value,
        is_prime=is_prime,
        solver_cap=solver_cap,
        truncated=truncated,
    )


def _parse_solutions(
    raw_solutions: object,
    n_value: int,
    input_path: Path,
    line_number: int,
) -> tuple[tuple[int, int, int], ...]:
    if not isinstance(raw_solutions, list):
        msg = f"{input_path}:{line_number}: solutions must be a list"
        raise ValueError(msg)

    solutions: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()
    for index, raw_terms in enumerate(raw_solutions, start=1):
        try:
            terms = _parse_solution_terms(raw_terms, input_path, line_number)
        except ValueError as exc:
            msg = f"{input_path}:{line_number}: invalid solution {index}: {exc}"
            raise ValueError(msg) from exc

        if terms in seen:
            msg = f"{input_path}:{line_number}: duplicate solution {index}"
            raise ValueError(msg)
        if not verify_triple(n_value, terms):
            msg = f"{input_path}:{line_number}: solution {index} does not verify for n={n_value}"
            raise ValueError(msg)

        seen.add(terms)
        solutions.append(terms)

    return tuple(sorted(solutions))


def _parse_solution_terms(
    raw_terms: object,
    input_path: Path,
    line_number: int,
) -> tuple[int, int, int]:
    if not isinstance(raw_terms, list):
        msg = f"{input_path}:{line_number}: terms must be a list of three integers"
        raise ValueError(msg)

    terms = _parse_terms(raw_terms, input_path, line_number)
    if terms is None:
        msg = f"{input_path}:{line_number}: terms must not be null"
        raise ValueError(msg)

    raw_tuple = tuple(raw_terms)
    if raw_tuple != terms:
        msg = f"{input_path}:{line_number}: terms must be strictly sorted"
        raise ValueError(msg)

    return terms


def _parse_terms(
    raw_terms: object,
    input_path: Path,
    line_number: int,
) -> tuple[int, int, int] | None:
    if raw_terms is None:
        return None
    if not isinstance(raw_terms, list | tuple):
        msg = f"{input_path}:{line_number}: terms must be a list of three integers or null"
        raise ValueError(msg)

    try:
        return normalize_terms(tuple(raw_terms))
    except ValueError as exc:
        msg = f"{input_path}:{line_number}: invalid terms: {exc}"
        raise ValueError(msg) from exc


def _optional_bool(
    value: object,
    field_name: str,
    input_path: Path,
    line_number: int,
) -> bool | None:
    if value is None:
        return None
    if type(value) is bool:
        return value
    msg = f"{input_path}:{line_number}: {field_name} must be a boolean when present"
    raise ValueError(msg)


def _optional_positive_int(
    value: object,
    field_name: str,
    input_path: Path,
    line_number: int,
) -> int | None:
    if value is None:
        return None
    if type(value) is int and value > 0:
        return value
    msg = f"{input_path}:{line_number}: {field_name} must be a positive integer"
    raise ValueError(msg)
