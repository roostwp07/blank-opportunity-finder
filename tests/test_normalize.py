from datetime import date, datetime, timezone

from finder import normalize as n

TODAY = date(2026, 11, 6)


def test_deadline_est_converted_to_utc():
    d = n.parse_deadline("Deadline: January 15, 2027, 11:59 pm EST.", "America/Toronto", TODAY)
    assert d.utc == datetime(2027, 1, 16, 4, 59, tzinfo=timezone.utc)
    assert d.tz == "America/Toronto" and not d.time_assumed


def test_deadline_cet_is_not_the_same_as_et():
    d = n.parse_deadline("Applications close 3 March 2027 at 23:59 CET", "America/Toronto", TODAY)
    assert d.utc == datetime(2027, 3, 3, 22, 59, tzinfo=timezone.utc)
    assert d.tz == "Europe/Paris"


def test_deadline_without_time_assumes_end_of_day_and_says_so():
    d = n.parse_deadline("Submissions due 2027-02-01", "America/Toronto", TODAY)
    assert d.time_assumed and d.utc == datetime(2027, 2, 2, 4, 59, tzinfo=timezone.utc)


def test_deadline_without_year_uses_next_occurrence():
    d = n.parse_deadline("Deadline: March 1", "America/Toronto", TODAY)
    assert d.utc.year == 2027


def test_ambiguous_numeric_date_is_refused():
    assert n.parse_deadline("Deadline: 01/02/2027", "America/Toronto", TODAY) is None


def test_no_deadline():
    assert n.parse_deadline("Open call, rolling basis.", "America/Toronto", TODAY) is None


def test_fee_variants():
    assert n.parse_fee("Entry fee: $25 CAD").amount == 25
    assert n.parse_fee("Entry fee: US$35").currency == "USD"
    assert n.parse_fee("Submission fee of €1,200").amount == 1200
    assert n.parse_fee("No application fee.").status == "free"
    assert n.parse_fee("Free to apply").status == "free"
    assert n.parse_fee("Open to all artists").status == "not_stated"  # never assumed free
    assert n.parse_fee("Fee: $20. Fee waivers available.").waiver is True


def test_mediums():
    assert n.detect_mediums("Open to painting and photography") == (["painting", "photography"], False)
    assert n.detect_mediums("Open to all disciplines") == ([], True)


def test_fingerprint_ignores_deadline_and_case():
    assert n.fingerprint("Example Gallery", "Winter Show!") == n.fingerprint("example gallery", "winter show")


def test_canadian_eligibility():
    assert n.canadian_eligibility("US residents only", "US", None) is False
    assert n.canadian_eligibility("international artists welcome", "PT", None) is True
    assert n.canadian_eligibility("some call", "PT", None) is None
