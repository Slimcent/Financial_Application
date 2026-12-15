import pytest

from Models.Dtos.Request.user_update_request import UserUpdateRequest

REQUIRED_FIELDS = ["last_name", "first_name", "email"]
NAME_FIELDS = ["last_name", "first_name"]


def test_valid_request_is_accepted(user_update_payload):
    assert UserUpdateRequest(**user_update_payload).model_dump() == user_update_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_update_payload, field, omit, assert_rejected):
    assert_rejected(UserUpdateRequest, omit(user_update_payload, field), field, "missing")


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_blank_text_is_rejected(user_update_payload, field, blank_value, assert_rejected):
    assert_rejected(UserUpdateRequest, {**user_update_payload, field: blank_value}, field)


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_invalid_names_are_rejected(user_update_payload, field, invalid_person_name, assert_rejected):
    assert_rejected(UserUpdateRequest, {**user_update_payload, field: invalid_person_name}, field)


def test_valid_email_is_trimmed_and_lowercased(user_update_payload, valid_email):
    raw, expected = valid_email

    assert UserUpdateRequest(**{**user_update_payload, "email": raw}).email == expected


def test_invalid_email_is_rejected(user_update_payload, invalid_email, assert_rejected):
    assert_rejected(UserUpdateRequest, {**user_update_payload, "email": invalid_email}, "email")


@pytest.mark.parametrize("field, value", [("password", "Str0ng#Pass"), ("role_id", 1)])
def test_fields_outside_profile_details_are_rejected(user_update_payload, field, value, assert_rejected):
    assert field not in UserUpdateRequest.model_fields
    assert_rejected(UserUpdateRequest, {**user_update_payload, field: value}, field, "extra_forbidden")
