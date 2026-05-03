from es.certs import Certificate, load_certificates, verify_certificate


def _assert_rejected_for_reason(certificate: Certificate, reason_fragment: str) -> None:
    report = verify_certificate(certificate)

    assert not report.accepted
    assert report.status == "rejected"
    assert any(reason_fragment in reason for reason in report.reasons)


def test_basic_certificates_load() -> None:
    certificates = load_certificates("certificates/basic.json")
    assert [certificate.name for certificate in certificates] == [
        "even_n",
        "n_divisible_by_3",
        "n_mod_3_eq_2",
    ]


def test_basic_certificates_are_accepted() -> None:
    certificates = load_certificates("certificates/basic.json")
    reports = [verify_certificate(certificate) for certificate in certificates]
    assert all(report.accepted for report in reports)


def test_discovered_certificates_are_accepted() -> None:
    certificates = load_certificates("certificates/discovered.json")
    reports = [verify_certificate(certificate) for certificate in certificates]
    assert [certificate.name for certificate in certificates] == [
        "n_multiple_5_mod_3_eq_1",
    ]
    assert all(report.accepted for report in reports)


def test_false_certificate_is_not_accepted() -> None:
    certificate = Certificate(
        name="false_identity",
        modulus=2,
        residues=(0,),
        min_n=4,
        terms=("n", "n + 1", "n + 2"),
        description="Intentionally false.",
    )

    report = verify_certificate(certificate)

    assert not report.accepted
    assert report.status == "rejected"


def test_non_integer_term_on_residue_class_is_rejected() -> None:
    certificate = Certificate(
        name="non_integer_on_odd_residue",
        modulus=2,
        residues=(1,),
        min_n=3,
        terms=("n/2", "n + 1", "n * (n + 1)"),
        description="n/2 is not integer-valued for odd n.",
    )

    _assert_rejected_for_reason(certificate, "term 1 is not an integer polynomial")


def test_zero_or_negative_term_is_rejected() -> None:
    certificate = Certificate(
        name="non_positive_term",
        modulus=2,
        residues=(0,),
        min_n=4,
        terms=("n - 6", "n/2 + 1", "(n/2) * (n/2 + 1)"),
        description="The first term is negative at n=4 and zero at n=6.",
    )

    _assert_rejected_for_reason(certificate, "term 1 positivity was not proved")


def test_repeated_terms_are_rejected() -> None:
    certificate = Certificate(
        name="repeated_terms",
        modulus=2,
        residues=(0,),
        min_n=4,
        terms=("n/2", "n/2", "(n/2) * (n/2 + 1)"),
        description="The first two terms are identical.",
    )

    _assert_rejected_for_reason(certificate, "terms 1 and 2 were not proved distinct")


def test_identity_matching_initial_samples_is_rejected_symbolically() -> None:
    certificate = Certificate(
        name="sample_only_identity",
        modulus=2,
        residues=(0,),
        min_n=4,
        terms=(
            "n/2",
            "n/2 + 1",
            "(n/2) * (n/2 + 1) + (n/2 - 2) * (n/2 - 3)",
        ),
        description="Matches the even certificate at n=4 and n=6 only.",
    )

    _assert_rejected_for_reason(certificate, "identity is not symbolically exact")


def test_certificate_with_one_valid_and_one_invalid_residue_is_rejected() -> None:
    certificate = Certificate(
        name="mixed_residue_certificate",
        modulus=2,
        residues=(0, 1),
        min_n=4,
        terms=("n/2", "n/2 + 1", "(n/2) * (n/2 + 1)"),
        description="The formula works for even n but is not integer-valued for odd n.",
    )

    _assert_rejected_for_reason(
        certificate,
        "residue 1: term 1 is not an integer polynomial",
    )


def test_term_with_zero_denominator_on_residue_is_rejected() -> None:
    certificate = Certificate(
        name="removable_singularity",
        modulus=2,
        residues=(0,),
        min_n=4,
        terms=(
            "((n - 4)/(n - 4)) * (n/2)",
            "n/2 + 1",
            "(n/2) * (n/2 + 1)",
        ),
        description="The first term is undefined at n=4 before cancellation.",
    )

    _assert_rejected_for_reason(
        certificate,
        "term 1 denominator was not proved nonzero",
    )
