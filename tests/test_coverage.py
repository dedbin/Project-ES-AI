from es.certs import load_certificates
from es.coverage import coverage_report


def test_coverage_modulo_6_for_basic_certificates() -> None:
    report = coverage_report(load_certificates("certificates/basic.json"), 6)

    assert report["covered"] == [0, 2, 3, 4, 5]
    assert report["uncovered"] == [1]
