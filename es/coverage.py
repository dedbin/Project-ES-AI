"""Residue coverage reports for accepted certificates."""

from math import lcm

from es.certs import Certificate, verify_certificate


def coverage_report(certificates: list[Certificate], modulus: int) -> dict[str, object]:
    """Report which residue classes modulo modulus are covered by accepted certificates."""
    if type(modulus) is not int or modulus <= 0:
        msg = "modulus must be a positive integer"
        raise ValueError(msg)

    accepted: list[Certificate] = []
    for certificate in certificates:
        report = verify_certificate(certificate)
        if report.accepted:
            accepted.append(certificate)

    common_modulus = modulus
    for certificate in accepted:
        common_modulus = lcm(common_modulus, certificate.modulus)

    covered: list[int] = []
    for residue in range(modulus):
        lifted_residues = range(residue, common_modulus, modulus)
        if all(_covered_by_any(lifted, accepted) for lifted in lifted_residues):
            covered.append(residue)

    uncovered = [residue for residue in range(modulus) if residue not in set(covered)]
    return {
        "modulus": modulus,
        "covered": covered,
        "uncovered": uncovered,
        "accepted_certificates": [certificate.name for certificate in accepted],
    }


def coverage_delta(
    base_certificates: list[Certificate],
    new_certificates: list[Certificate],
    modulus: int,
) -> dict[str, object]:
    """Compare base residue coverage against base plus accepted new certificates."""
    base_report = coverage_report(base_certificates, modulus)
    combined_report = coverage_report(base_certificates + new_certificates, modulus)

    base_covered = set(_int_list(base_report["covered"]))
    new_covered = set(_int_list(combined_report["covered"]))
    return {
        "modulus": modulus,
        "base_covered": sorted(base_covered),
        "new_covered": sorted(new_covered),
        "newly_covered": sorted(new_covered - base_covered),
        "still_uncovered": sorted(set(range(modulus)) - new_covered),
    }


def _covered_by_any(residue: int, certificates: list[Certificate]) -> bool:
    return any(residue % cert.modulus in cert.residues for cert in certificates)


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "coverage field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]
