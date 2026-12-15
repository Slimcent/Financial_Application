import pytest

from Models.Dtos.Request.account_type_create_request import AccountTypeCreateRequest

REQUIRED_FIELDS = ["code", "name"]


def test_valid_creation_request_is_accepted(account_type_create_payload):
    assert AccountTypeCreateRequest(**account_type_create_payload).model_dump() == account_type_create_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(account_type_create_payload, field, omit, assert_rejected):
    assert_rejected(AccountTypeCreateRequest, omit(account_type_create_payload, field), field, "missing")


# ---------------------------------------------------------------------------
# code: the row's stable identifier, given only when the row is created
# ---------------------------------------------------------------------------

def test_valid_code_is_accepted_and_normalised_to_upper_case(account_type_create_payload, valid_code):
    raw, expected = valid_code

    assert AccountTypeCreateRequest(**{**account_type_create_payload, "code": raw}).code == expected


def test_invalid_code_is_rejected(account_type_create_payload, invalid_code, assert_rejected):
    assert_rejected(AccountTypeCreateRequest, {**account_type_create_payload, "code": invalid_code}, "code")


def test_blank_code_is_rejected(account_type_create_payload, blank_value, assert_rejected):
    assert_rejected(AccountTypeCreateRequest, {**account_type_create_payload, "code": blank_value}, "code")


# ---------------------------------------------------------------------------
# name
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Savings", "Savings"),
    ("  Fixed Deposit (12M) ", "Fixed Deposit (12M)"),
    ("x" * 50, "x" * 50),
], ids=["simple", "trimmed", "max-length"])
def test_valid_name_is_accepted(account_type_create_payload, raw, expected):
    assert AccountTypeCreateRequest(**{**account_type_create_payload, "name": raw}).name == expected


def test_blank_name_is_rejected(account_type_create_payload, blank_value, assert_rejected):
    assert_rejected(AccountTypeCreateRequest, {**account_type_create_payload, "name": blank_value}, "name")


@pytest.mark.parametrize("value, error_type", [
    ("x" * 51, "string_too_long"),
    (5, "string_type"),
    (None, "string_type"),
], ids=["too-long", "int", "none"])
def test_invalid_name_is_rejected(account_type_create_payload, value, error_type, assert_rejected):
    assert_rejected(AccountTypeCreateRequest, {**account_type_create_payload, "name": value}, "name", error_type)
