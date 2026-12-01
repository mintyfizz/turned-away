"""Every case below is a real string taken from RASFF Window."""
import pytest

from rasff.parse import parse_unit, parse_value, to_float


@pytest.mark.parametrize("raw, expected_max", [
    ("0.073", 0.073),
    ("0,15", 0.15),
    ("1100", 1100.0),
    ("17.6+/-5.3", 17.6),
    ("14,3 +/- 2,9", 14.3),
    ("371 +/- 93 ", 371.0),
    ("0,6; 0,363; 0,5", 0.6),
    ("3,5; 6,6; 2,0", 6.6),
    ("6.00", 6.0),
    ("8 µg", 8.0),
])
def test_numeric(raw, expected_max):
    p = parse_value(raw)
    assert p.status == "numeric"
    assert p.value_max == pytest.approx(expected_max)


def test_uncertainty_kept():
    p = parse_value("49.5+/-11.6")
    assert p.uncertainty == pytest.approx(11.6)


def test_multiple_samples_flagged():
    p = parse_value("0,6; 0,363; 0,5")
    assert p.values == [0.6, 0.363, 0.5]
    assert "multiple_samples" in p.flags


@pytest.mark.parametrize("raw, sign", [("<0.01", "<"), ("> 1000", ">")])
def test_censored(raw, sign):
    assert parse_value(raw).censor == sign


@pytest.mark.parametrize("raw, q", [
    ("positiv", "detected"), ("detected", "detected"),
    ("no detected", "absent"), ("nicht nachweisbar", "absent"),
])
def test_qualitative(raw, q):
    p = parse_value(raw)
    assert p.status == "qualitative" and p.qualitative == q


@pytest.mark.parametrize("raw, q", [
    ("Wykryto", "detected"), ("nie wykryto", "absent"), ("nachweisbar", "detected"),
    ("Abscence", "absent"), ("no presence", "absent"),
    ("PRESENCE/25GR IN  2 OUT OF 5 UNITS", "detected"),
    ("NOT ALLOWED IN THE SPECIFIC KIND OF FOOD", "not_permitted"),
    ("UNDECLARED", "not_permitted"),
])
def test_qualitative_found_in_the_wild(raw, q):
    assert parse_value(raw).qualitative == q


def test_scientific_notation_sample_list():
    p = parse_value("1)1.5E+03cfu/g , 2)3.7E+02cfu/g , 3)5.8E+03cfu/g , 4)8.1E+03cfu/g")
    assert p.status == "numeric"
    assert p.value_max == pytest.approx(8100)
    assert len(p.values) == 4


def test_leading_zero_is_not_ambiguous():
    assert "ambiguous_separator" not in parse_value("0,035 +/- 0,017").flags
    assert parse_value("0,035 +/- 0,017").value_max == pytest.approx(0.035)


def test_free_text_is_not_guessed():
    p = parse_value("presence of foreign, strong mold-like odor”")
    assert p.status in {"unparsed", "qualitative"}
    assert p.value_max is None


def test_empty():
    assert parse_value(None).status == "empty"
    assert parse_value("  ").status == "empty"


def test_thousands_and_ambiguity():
    assert to_float("1.234,5")[0] == pytest.approx(1234.5)
    assert to_float("1,234.5")[0] == pytest.approx(1234.5)
    v, flags = to_float("1,100")
    assert v == pytest.approx(1.1) and "ambiguous_separator" in flags


@pytest.mark.parametrize("raw, unit, family, factor", [
    ("mg/kg - ppm", "mg/kg", "mass_per_kg", 1.0),
    ("µg/kg - ppb", "µg/kg", "mass_per_kg", 0.001),
    ("CFU/g", "cfu/g", "microbiological", None),
    ("/25g", "/25g", "microbiological", None),
    ("µg/g", "µg/g", "mass_per_kg", 1.0),
    ("ug/kg", "µg/kg", "mass_per_kg", 0.001),
    (None, None, "none", None),
])
def test_units(raw, unit, family, factor):
    u = parse_unit(raw)
    assert u.family == family
    assert u.unit == unit
    assert u.to_mg_per_kg == factor


def test_unit_split_across_fields():
    # limit "8 µg" with unit "/kg" (ochratoxin A in dried figs)
    u = parse_unit("/kg", value_text="8 µg")
    assert u.unit == "µg/kg" and u.to_mg_per_kg == 0.001


@pytest.mark.parametrize("raw", ["/", " - ", "mg/kg", "; ;"])
def test_separators_or_unit_only_are_unparsed_not_a_crash(raw):
    # found in real RASFF data: a value field that holds only a separator or a unit
    assert parse_value(raw).status == "unparsed"
