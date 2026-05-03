"""Checkpointed novelty-oriented certificate search orchestration."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import asdict
import json
from pathlib import Path

from es.bank import SolutionBankRecord
from es.certs import Certificate
from es.coverage import coverage_delta, coverage_report
from es.curation import (
    CandidateSource,
    CurationResult,
    curate_certificate_sources,
    selected_certificates,
)
from es.curation_sources import candidate_sources_from_grid_report
from es.grid_mining import BranchMiningOptions, mine_branch_candidate_grid
from es.novelty import classify_certificate_bank
from es.novelty_payloads import (
    certificate_to_dict,
    certificates_from_payload,
)


ProgressLog = Callable[[str], None]


def default_target_residues(
    base_certificates: Sequence[Certificate],
    coverage_modulus: int,
) -> tuple[int, ...]:
    """Return still-uncovered residues in deterministic search order."""
    report = coverage_report(list(base_certificates), coverage_modulus)
    uncovered = report["uncovered"]
    if not isinstance(uncovered, list):
        msg = "coverage report returned invalid uncovered field"
        raise TypeError(msg)
    return tuple(int(residue) for residue in uncovered)


def run_checkpointed_novelty_search(
    records: Sequence[SolutionBankRecord],
    *,
    input_data: str,
    modulus: int,
    base_certificates: Sequence[Certificate],
    coverage_modulus: int,
    lift_bound: int,
    options: BranchMiningOptions,
    out_path: str,
    checkpoint_path: str,
    accepted_certs_out: str | None,
    residues: Sequence[int] | None = None,
    resume: bool = False,
    family_aware: bool = False,
    max_residues_per_run: int | None = None,
    progress: ProgressLog | None = None,
) -> dict[str, object]:
    """Run support-guided novelty search with after-each-residue checkpoints."""
    _validate_positive_int(modulus, "modulus")
    _validate_positive_int(coverage_modulus, "coverage_modulus")
    _validate_positive_int(lift_bound, "lift_bound")
    if max_residues_per_run is not None:
        _validate_positive_int(max_residues_per_run, "max_residues_per_run")

    base_list = list(base_certificates)
    target_residues = (
        default_target_residues(base_list, coverage_modulus)
        if residues is None
        else tuple(residues)
    )
    _validate_residues(target_residues, modulus)
    _emit_progress(
        progress,
        (
            f"target residues: {len(target_residues)}; modulus={modulus}; "
            f"coverage_modulus={coverage_modulus}; lift_bound={lift_bound}"
        ),
    )

    config = _search_config(
        input_data=input_data,
        modulus=modulus,
        base_certificates=base_list,
        coverage_modulus=coverage_modulus,
        lift_bound=lift_bound,
        options=options,
        target_residues=target_residues,
        family_aware=family_aware,
    )
    state = _load_or_create_state(
        checkpoint_path=checkpoint_path,
        resume=resume,
        config=config,
    )
    _refresh_state(
        state,
        base_list,
        coverage_modulus=coverage_modulus,
        status="running",
    )
    _write_json(out_path, state)
    _write_json(checkpoint_path, state)

    processed = set(_int_list(state["processed_residues"]))
    remaining = [residue for residue in target_residues if residue not in processed]
    if max_residues_per_run is not None:
        remaining = remaining[:max_residues_per_run]
    _emit_progress(
        progress,
        (
            f"checkpoint ready: processed={len(processed)}; "
            f"remaining_total={len(_int_list(state['remaining_residues']))}; "
            f"scheduled_this_run={len(remaining)}"
        ),
    )

    try:
        for residue_index, residue in enumerate(remaining, start=1):
            current_remaining = set(_int_list(state["remaining_residues"]))
            if family_aware and residue not in current_remaining:
                _emit_progress(
                    progress,
                    (
                        f"residue {residue_index}/{len(remaining)} skipped: "
                        f"{residue}; covered_by_family=true"
                    ),
                )
                continue

            _emit_progress(
                progress,
                f"residue {residue_index}/{len(remaining)} start: {residue}",
            )
            residue_report = mine_branch_candidate_grid(
                records,
                input_data=input_data,
                modulus=modulus,
                residues=(residue,),
                options=options,
                base_certificates=base_list,
                coverage_modulus=coverage_modulus,
                progress=progress,
            )
            accepted_sources = candidate_sources_from_grid_report(residue_report)
            accepted = [source.certificate for source in accepted_sources]
            novelty_report = classify_certificate_bank(
                base_list,
                accepted,
                lift_bound=lift_bound,
                coverage_modulus=coverage_modulus,
            )
            _append_residue_result(
                state,
                residue=residue,
                grid_report=residue_report,
                novelty_report=novelty_report,
                accepted=accepted,
                accepted_sources=accepted_sources,
                base_certificates=base_list,
                coverage_modulus=coverage_modulus,
                family_aware=family_aware,
            )
            _refresh_state(
                state,
                base_list,
                coverage_modulus=coverage_modulus,
                status="running",
            )
            _write_outputs(
                state,
                out_path=out_path,
                checkpoint_path=checkpoint_path,
                accepted_certs_out=accepted_certs_out,
            )
            _emit_progress(
                progress,
                (
                    f"residue {residue_index}/{len(remaining)} done: {residue}; "
                    f"accepted={len(accepted)}; "
                    f"novelty={int(novelty_report['novelty_candidate_count'])}; "
                    f"processed={len(_int_list(state['processed_residues']))}; "
                    f"remaining={len(_int_list(state['remaining_residues']))}"
                ),
            )
    except KeyboardInterrupt:
        _refresh_state(
            state,
            base_list,
            coverage_modulus=coverage_modulus,
            status="interrupted",
        )
        _write_outputs(
            state,
            out_path=out_path,
            checkpoint_path=checkpoint_path,
            accepted_certs_out=accepted_certs_out,
        )
        _emit_progress(progress, "interrupted: checkpoint and report were written")
        return state

    final_status = "complete" if not state["remaining_residues"] else "partial"
    _refresh_state(
        state,
        base_list,
        coverage_modulus=coverage_modulus,
        status=final_status,
    )
    _write_outputs(
        state,
        out_path=out_path,
        checkpoint_path=checkpoint_path,
        accepted_certs_out=accepted_certs_out,
    )
    _emit_progress(
        progress,
        (
            f"finished: status={final_status}; "
            f"processed={len(_int_list(state['processed_residues']))}; "
            f"remaining={len(_int_list(state['remaining_residues']))}; "
            f"accepted={int(state['accepted_candidate_count'])}; "
            f"novelty={int(state['novelty_candidate_count'])}"
        ),
    )
    return state


def _load_or_create_state(
    *,
    checkpoint_path: str,
    resume: bool,
    config: dict[str, object],
) -> dict[str, object]:
    path = Path(checkpoint_path)
    if resume and path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            msg = "checkpoint must contain a JSON object"
            raise TypeError(msg)
        loaded_config = loaded.get("config")
        if (
            isinstance(loaded_config, dict)
            and "family_aware" not in loaded_config
            and config.get("family_aware") is False
        ):
            loaded_config["family_aware"] = False
        if loaded.get("config") != config:
            msg = "checkpoint configuration does not match this search"
            raise ValueError(msg)
        return loaded

    return {
        "version": 1,
        "source": "novelty_targeted_search",
        "config": config,
        "status": "running",
        "processed_residues": [],
        "remaining_residues": list(config["target_residues"]),
        "residue_reports": [],
        "accepted_certificates": [],
        "accepted_candidate_count": 0,
        "novelty_candidate_count": 0,
        "coverage_delta": None,
        "notes": [
            "Search uses empirical support mining only as a hypothesis generator.",
            "Accepted results still require symbolic certificate verification.",
        ],
    }


def _search_config(
    *,
    input_data: str,
    modulus: int,
    base_certificates: Sequence[Certificate],
    coverage_modulus: int,
    lift_bound: int,
    options: BranchMiningOptions,
    target_residues: Sequence[int],
    family_aware: bool,
) -> dict[str, object]:
    return {
        "input_data": input_data,
        "modulus": modulus,
        "base_certificate_names": [
            certificate.name for certificate in base_certificates
        ],
        "coverage_modulus": coverage_modulus,
        "lift_bound": lift_bound,
        "options": asdict(options),
        "target_residues": list(target_residues),
        "family_aware": family_aware,
    }


def _append_residue_result(
    state: dict[str, object],
    *,
    residue: int,
    grid_report: dict[str, object],
    novelty_report: dict[str, object],
    accepted: Sequence[Certificate],
    accepted_sources: Sequence[CandidateSource],
    base_certificates: Sequence[Certificate],
    coverage_modulus: int,
    family_aware: bool,
) -> None:
    residue_reports = _list_field(state, "residue_reports")
    grid_residue_reports = _list_field(grid_report, "residue_reports")
    if len(grid_residue_reports) != 1:
        msg = "single-residue grid report was expected"
        raise ValueError(msg)

    residue_entry: dict[str, object] = {
        "residue": residue,
        "grid": grid_residue_reports[0],
        "novelty": novelty_report,
    }
    residue_reports.append(residue_entry)
    processed = _list_field(state, "processed_residues")
    processed.append(residue)
    accepted_payload = _list_field(state, "accepted_certificates")
    if family_aware:
        curation = _replace_family_aware_certificates(
            accepted_payload,
            base_certificates=base_certificates,
            accepted_sources=accepted_sources,
            coverage_modulus=coverage_modulus,
        )
        residue_entry["family_curation"] = _family_curation_summary(
            curation,
            accepted_sources,
        )
    else:
        accepted_payload.extend(
            certificate_to_dict(certificate) for certificate in accepted
        )


def _replace_family_aware_certificates(
    accepted_payload: list[object],
    *,
    base_certificates: Sequence[Certificate],
    accepted_sources: Sequence[CandidateSource],
    coverage_modulus: int,
) -> CurationResult:
    existing_sources = [
        CandidateSource(certificate=certificate, raw_index=index)
        for index, certificate in enumerate(certificates_from_payload(accepted_payload))
    ]
    curation = curate_certificate_sources(
        list(base_certificates),
        existing_sources + list(accepted_sources),
        coverage_modulus=coverage_modulus,
    )
    accepted_payload.clear()
    accepted_payload.extend(
        certificate_to_dict(certificate)
        for certificate in selected_certificates(curation)
    )
    return curation


def _family_curation_summary(
    curation: CurationResult,
    accepted_sources: Sequence[CandidateSource],
) -> dict[str, object]:
    source_names = {source.certificate.name for source in accepted_sources}
    selected_sources: list[str] = []
    discarded_sources: list[str] = []
    for selection in curation.selected_families:
        selected_name = selection.selected.source.certificate.name
        if selected_name in source_names:
            selected_sources.append(selected_name)
        discarded_sources.extend(
            alternative.source.certificate.name
            for alternative in selection.alternatives
            if alternative.source.certificate.name in source_names
        )

    skipped_sources = [
        evaluation.source.certificate.name
        for evaluation in curation.skipped
        if evaluation.source.certificate.name in source_names
    ]
    return {
        "new_source_count": len(accepted_sources),
        "selected_family_count": len(curation.selected_families),
        "selected_new_sources": selected_sources,
        "discarded_new_sources": discarded_sources,
        "skipped_new_sources": skipped_sources,
    }


def _refresh_state(
    state: dict[str, object],
    base_certificates: Sequence[Certificate],
    *,
    coverage_modulus: int,
    status: str,
) -> None:
    target_residues = _int_list(_dict_field(state, "config")["target_residues"])
    family_aware = bool(_dict_field(state, "config").get("family_aware", False))
    processed_residues = _int_list(state["processed_residues"])
    processed_set = set(processed_residues)
    remaining = [residue for residue in target_residues if residue not in processed_set]
    accepted = certificates_from_payload(_list_field(state, "accepted_certificates"))
    delta = coverage_delta(list(base_certificates), accepted, coverage_modulus)
    if family_aware:
        combined_report = coverage_report(
            list(base_certificates) + accepted,
            coverage_modulus,
        )
        covered = set(_int_list(combined_report["covered"]))
        remaining = [
            residue for residue in remaining if residue % coverage_modulus not in covered
        ]
    state["status"] = status
    state["remaining_residues"] = remaining
    state["accepted_candidate_count"] = len(accepted)
    state["novelty_candidate_count"] = _novelty_candidate_count(state)
    state["coverage_delta"] = delta


def _write_outputs(
    state: dict[str, object],
    *,
    out_path: str,
    checkpoint_path: str,
    accepted_certs_out: str | None,
) -> None:
    _write_json(out_path, state)
    _write_json(checkpoint_path, state)
    accepted = _list_field(state, "accepted_certificates")
    if accepted_certs_out is not None and accepted:
        _write_json(
            accepted_certs_out,
            {"version": 1, "certificates": accepted},
        )


def _novelty_candidate_count(state: dict[str, object]) -> int:
    total = 0
    for residue_report in _list_field(state, "residue_reports"):
        novelty = _dict_field(residue_report, "novelty")
        total += int(novelty["novelty_candidate_count"])
    return total


def _write_json(path: str, payload: dict[str, object]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _emit_progress(progress: ProgressLog | None, message: str) -> None:
    if progress is not None:
        progress(message)


def _validate_residues(residues: Sequence[int], modulus: int) -> None:
    if not residues:
        msg = "at least one target residue is required"
        raise ValueError(msg)
    for residue in residues:
        if type(residue) is not int or residue < 0 or residue >= modulus:
            msg = "target residues must satisfy 0 <= residue < modulus"
            raise ValueError(msg)


def _validate_positive_int(value: int, name: str) -> None:
    if type(value) is not int or value <= 0:
        msg = f"{name} must be a positive integer"
        raise ValueError(msg)


def _dict_field(value: object, key: str) -> dict[str, object]:
    if not isinstance(value, dict):
        msg = "expected dictionary"
        raise TypeError(msg)
    field = value[key]
    if not isinstance(field, dict):
        msg = f"{key} must be a dictionary"
        raise TypeError(msg)
    return field


def _list_field(value: object, key: str) -> list[object]:
    if not isinstance(value, dict):
        msg = "expected dictionary"
        raise TypeError(msg)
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
