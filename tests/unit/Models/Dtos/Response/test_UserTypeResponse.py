"""UserTypeResponse (Models/Dtos/Response/UserTypeResponse.py)."""
import pytest

from Models.Dtos.Response.UserTypeResponse import UserTypeResponse

REQUIRED_FIELDS = ["user_type_id", "name", "active"]


def test_valid_response_is_accepted(user_type_response_payload):
    assert UserTypeResponse(**user_type_response_payload).model_dump() == user_type_response_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_type_response_payload, field, omit, assert_rejected):
    assert_rejected(UserTypeResponse, omit(user_type_response_payload, field), field, "missing")


def test_invalid_user_type_id_is_rejected(user_type_response_payload, invalid_integer, assert_rejected):
    assert_rejected(UserTypeResponse, {**user_type_response_payload, "user_type_id": invalid_integer}, "user_type_id")


def test_name_must_be_text(user_type_response_payload, invalid_text, assert_rejected):
    assert_rejected(UserTypeResponse, {**user_type_response_payload, "name": invalid_text}, "name")


@pytest.mark.parametrize("value", ["maybe", 2, None])
def test_invalid_active_flag_is_rejected(user_type_response_payload, value, assert_rejected):
    assert_rejected(UserTypeResponse, {**user_type_response_payload, "active": value}, "active")


def test_serialised_as_json_values(user_type_response_payload):
    assert UserTypeResponse(**user_type_response_payload).model_dump_json() == \
           '{"user_type_id":1,"name":"Customer","active":true}'


@pytest.mark.parametrize("name", ["customer_type", "staff_type"])
def test_user_type_entity_values_make_a_valid_response(entity_graph, name):
    user_type = getattr(entity_graph, name)

    response = UserTypeResponse(user_type_id=user_type.Id, name=user_type.Name, active=user_type.Active)

    assert (response.user_type_id, response.name, response.active) == (user_type.Id, user_type.Name, True)
