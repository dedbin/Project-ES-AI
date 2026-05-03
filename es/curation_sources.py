"""Input adapters for family-aware certificate curation."""

from __future__ import annotations

import json
from pathlib import Path

from es.candidates import candidate_to_certificate
from es.certs import Certificate
from es.curation import CandidateSource
from es.novelty_payloads import candidate_report_from_dict


def load_candidate_sources(path: str) -> list[CandidateSource]:
    """Load candidate sources from a certificate-bank JSON payload."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = "candidate file must contain a JSON object"
        raise TypeError(msg)

    sources: list[CandidateSource] = []
    for raw_index, item in enumerate(_list_field(raw, "certificates")):
        if not isinstance(item, dict):
            msg = "certificate entries must be JSON objects"
            raise TypeError(msg)

        samples = tuple(_int_list(item.get("samples", [])))
        support_count = _support_count(item, samples)
        sources.append(
            CandidateSource(
                certificate=Certificate(
                    name=str(item["name"]),
                    modulus=int(item["modulus"]),
                    residues=tuple(_int_list(item["residues"])),
                    min_n=int(item["min_n"]),
                    terms=tuple(str(term) for term in _list_field(item, "terms")),  # type: ignore[arg-type]
                    description=str(item.get("description", "")),
                ),
                raw_index=raw_index,
                support_count=support_count,
                samples=samples,
                source_path=path,
            )
        )
    return sources


def candidate_sources_from_grid_report(
    report: dict[str, object],
) -> list[CandidateSource]:
    """Extract accepted raw candidate sources from a grid mining report."""
    sources: list[CandidateSource] = []
    raw_index = 0
    for residue_report in _list_field(report, "residue_reports"):
        for raw_candidate in _list_field(residue_report, "candidates"):
            if not isinstance(raw_candidate, dict):
                continue
            if raw_candidate.get("status") != "accepted":
                continue

            candidate = candidate_report_from_dict(raw_candidate)
            support_count = (
                candidate.sample_count
                if candidate.support_count is None
                else candidate.support_count
            )
            sources.append(
                CandidateSource(
                    certificate=candidate_to_certificate(candidate),
                    raw_index=raw_index,
                    support_count=support_count,
                    samples=candidate.samples,
                )
            )
            raw_index += 1
    return sources


def _support_count(item: dict[str, object], samples: tuple[int, ...]) -> int:
    if "support_count" in item:
        return int(item["support_count"])
    if "sample_count" in item:
        return int(item["sample_count"])
    return len(samples)


def _list_field(value: dict[str, object], key: str) -> list[object]:
    field = value[key]
    if not isinstance(field, list):
        msg = f"{key} must be a list"
        raise TypeError(msg)
    return field


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]
