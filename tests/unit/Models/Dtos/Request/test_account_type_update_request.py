import pytest

from Models.Dtos.Request.account_type_update_request import AccountTypeUpdateRequest


@pytest.mark.parametrize("raw, expected", [
    ("Savings", "Savings"),
    ("  Fixed Deposit (12M) ", "Fixed Deposit (12M)"),
    ("x" * 50, "x" * 50),
], ids=["simple", "trimmed", "max-length"])
def test_valid_name_is_accepted(raw, expected):
    assert AccountTypeUpdateRequest(name=raw).name == expected


def test_missing_name_is_rejected(assert_rejected):
    assert_rejected(AccountTypeUpdateRequest, {}, "name", "missing")


def test_blank_name_is_rejected(blank_value, assert_rejected):
    assert_rejected(AccountTypeUpdateRequest, {"name": blank_value}, "name")


@pytest.mark.parametrize("value, error_type", [
    ("x" * 51, "string_too_long"),
    (5, "string_type"),
    (None, "string_type"),
], ids=["too-long", "int", "none"])
def test_invalid_name_is_rejected(value, error_type, assert_rejected):
    assert_rejected(AccountTypeUpdateRequest, {"name": value}, "name", error_type)


@pytest.mark.parametrize("field, value", [("code", "FIXED_DEPOSIT")])
def test_fields_that_never_change_are_not_part_of_the_request(account_type_update_payload, field, value, assert_rejected):
    # The code of an account type is set when the row is created and never changed afterwards.
    assert field not in AccountTypeUpdateRequest.model_fields
    assert_rejected(AccountTypeUpdateRequest, {**account_type_update_payload, field: value}, field, "extra_forbidden")
