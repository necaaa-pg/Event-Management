"""Focused unit tests for the temporary F2 phone normalization utility."""

import pytest

from phone_utils import normalize_phone


def test_valid_mobile_number():
    assert normalize_phone("+91", "9876543210") == ("+91", "9876543210")


def test_mobile_containing_spaces():
    assert normalize_phone("+91", "98765 43210") == ("+91", "9876543210")


def test_mobile_containing_hyphens_and_parentheses():
    assert normalize_phone("+1", "(415) 555-0199") == ("+1", "4155550199")


def test_minimum_6_digit_length():
    assert normalize_phone("+65", "123456") == ("+65", "123456")


def test_maximum_15_digit_length():
    assert normalize_phone("+971", "123456789012345") == ("+971", "123456789012345")


def test_fewer_than_6_digits_rejected():
    with pytest.raises(ValueError, match="between 6 and 15 digits"):
        normalize_phone("+91", "12345")


def test_more_than_15_digits_rejected():
    with pytest.raises(ValueError, match="between 6 and 15 digits"):
        normalize_phone("+91", "1234567890123456")


@pytest.mark.parametrize("raw_mobile", ["", "   ", "--- ()"])
def test_empty_mobile_input_rejected(raw_mobile):
    with pytest.raises(ValueError, match="required"):
        normalize_phone("+91", raw_mobile)


@pytest.mark.parametrize(
    "bad_isd",
    ["", "91", "+", "+abc", "0091", "+91 ", " +91", "+1234", "+123456", "+91-"],
)
def test_invalid_isd_rejected(bad_isd):
    with pytest.raises(ValueError, match="Invalid ISD code"):
        normalize_phone(bad_isd, "9876543210")


def test_leading_zero_preservation():
    assert normalize_phone("+44", "07700 900123") == ("+44", "07700900123")


def test_different_isd_codes_with_identical_mobile_numbers():
    india = normalize_phone("+91", "9876543210")
    singapore = normalize_phone("+65", "9876543210")
    assert india == ("+91", "9876543210")
    assert singapore == ("+65", "9876543210")
    assert india != singapore


def test_double_zero_prefix_not_converted():
    # Must NOT auto-convert '00' into '+' or strip digits.
    with pytest.raises(ValueError, match="Invalid ISD code"):
        normalize_phone("0091", "9876543210")
    assert normalize_phone("+91", "00987654") == ("+91", "00987654")


def test_non_string_inputs_rejected():
    with pytest.raises(ValueError, match="ISD code must be a string"):
        normalize_phone(91, "9876543210")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Mobile number must be a string"):
        normalize_phone("+91", 9876543210)  # type: ignore[arg-type]


def test_returns_strings():
    isd_out, mobile_out = normalize_phone("+65", "9123 4567")
    assert type(isd_out) is str
    assert type(mobile_out) is str
