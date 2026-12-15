import uuid

import pytest

from Models.Dtos.Request.user_role_request import UserRoleRequest
from tests.unit.Models.Dtos.Request.conftest import VALID_USER_ID


def test_valid_request_is_accepted(user_role_payload):
    request = UserRoleRequest(**user_role_payload)

    assert (request.user_id, request.role_id) == (uuid.UUID(VALID_USER_ID), user_role_payload["role_id"])


@pytest.mark.parametrize("field", ["user_id", "role_id"])
def test_missing_field_is_rejected(user_role_payload, field, omit, assert_rejected):
    assert_rejected(UserRoleRequest, omit(user_role_payload, field), field, "missing")


def test_valid_role_id_is_accepted(user_role_payload, valid_identifier):
    assert UserRoleRequest(**{**user_role_payload, "role_id": valid_identifier}).role_id == valid_identifier


def test_invalid_role_id_is_rejected(user_role_payload, invalid_identifier, assert_rejected):
    assert_rejected(UserRoleRequest, {**user_role_payload, "role_id": invalid_identifier}, "role_id")


@pytest.mark.parametrize("value", ["not-a-guid", 12345, b"\x00" * 16, None], ids=["text", "int", "bytes", "none"])
def test_invalid_user_id_is_rejected(user_role_payload, value, assert_rejected):
    assert_rejected(UserRoleRequest, {**user_role_payload, "user_id": value}, "user_id")
