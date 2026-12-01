import pytest

from Models.Dtos.Request.UserTypeRequest import UserTypeRequest


@pytest.mark.parametrize("raw, expected", [
    ("Partner", "Partner"),
    ("  Branch Partner ", "Branch Partner"),
    ("x" * 50, "x" * 50),
], ids=["simple", "trimmed", "max-length"])
def test_valid_name_is_accepted(raw, expected):
    assert UserTypeRequest(name=raw).name == expected


def test_missing_name_is_rejected(assert_rejected):
    assert_rejected(UserTypeRequest, {}, "name", "missing")


def test_blank_name_is_rejected(blank_value, assert_rejected):
    assert_rejected(UserTypeRequest, {"name": blank_value}, "name")


@pytest.mark.parametrize("value, error_type", [
    ("x" * 51, "string_too_long"),   # UserTypes.Name is VARCHAR(50)
    (5, "string_type"),
    (None, "string_type"),
], ids=["too-long", "int", "none"])
def test_invalid_name_is_rejected(value, error_type, assert_rejected):
    assert_rejected(UserTypeRequest, {"name": value}, "name", error_type)
