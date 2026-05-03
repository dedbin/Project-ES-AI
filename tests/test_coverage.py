from es.certs import load_certificates
from es.coverage import coverage_delta, coverage_report


def test_coverage_modulo_6_for_basic_certificates() -> None:
    report = coverage_report(load_certificates("certificates/basic.json"), 6)

    assert report["covered"] == [0, 2, 3, 4, 5]
    assert report["uncovered"] == [1]


def test_coverage_delta_reports_newly_covered_residues() -> None:
    report = coverage_delta([], load_certificates("certificates/basic.json"), 6)

    assert report["base_covered"] == []
    assert report["new_covered"] == [0, 2, 3, 4, 5]
    assert report["newly_covered"] == [0, 2, 3, 4, 5]
    assert report["still_uncovered"] == [1]


def test_discovered_certificate_extends_basic_coverage_modulo_30() -> None:
    report = coverage_delta(
        load_certificates("certificates/basic.json"),
        load_certificates("certificates/discovered.json"),
        30,
    )

    assert report["newly_covered"] == [25]
    assert report["still_uncovered"] == [1, 7, 13, 19]


def test_discovered_certificate_extends_basic_coverage_modulo_840() -> None:
    report = coverage_delta(
        load_certificates("certificates/basic.json"),
        load_certificates("certificates/discovered.json"),
        840,
    )

    assert report["newly_covered"] == list(range(25, 840, 30))
