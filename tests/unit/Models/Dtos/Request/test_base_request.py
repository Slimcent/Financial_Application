"""Shared configuration from Models/Dtos/Request/base_request.py, verified through the request models that use it."""
import importlib
import inspect
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from Models.Dtos.Request.account_type_create_request import AccountTypeCreateRequest
from Models.Dtos.Request.account_type_update_request import AccountTypeUpdateRequest
from Models.Dtos.Request.claim_request import ClaimRequest
from Models.Dtos.Request.customer_create_request import CustomerCreateRequest
from Models.Dtos.Request.customer_update_request import CustomerUpdateRequest
from Models.Dtos.Request.role_claim_request import RoleClaimRequest
from Models.Dtos.Request.role_claims_request import RoleClaimsRequest
from Models.Dtos.Request.role_filter_request import RoleFilterRequest
from Models.Dtos.Request.role_users_move_request import RoleUsersMoveRequest
from Models.Dtos.Request.roles_create_request import RolesCreateRequest
from Models.Dtos.Request.roles_update_request import RolesUpdateRequest, RoleUpdateItemRequest
from Models.Dtos.Request.role_create_request import RoleCreateRequest
from Models.Dtos.Request.role_update_request import RoleUpdateRequest
from Models.Dtos.Request.staff_create_request import StaffCreateRequest
from Models.Dtos.Request.staff_update_request import StaffUpdateRequest
from Models.Dtos.Request.user_update_request import UserUpdateRequest
from Models.Dtos.Request.user_claim_request import UserClaimRequest
from Models.Dtos.Request.user_claims_request import UserClaimsRequest
from Models.Dtos.Request.user_create_request import UserCreateRequest
from Models.Dtos.Request.user_role_change_request import UserRoleChangeRequest
from Models.Dtos.Request.user_role_request import UserRoleRequest
from Models.Dtos.Request.user_type_create_request import UserTypeCreateRequest
from Models.Dtos.Request.user_type_update_request import UserTypeUpdateRequest
from Models.Dtos.Request.base_request import BaseRequest
from Models.Dtos.Request.fund_account_request import FundAccountRequest
from Models.Dtos.Request.pagination_request import PaginationRequest
from Models.Dtos.Request.transaction_request import (
    FundsTransferRequest,
    TransactionRequest,
    TransactionsRequest,
    UserTransactionsRequest,
)

# Every request model with the fixture that provides a valid payload (None: all fields have defaults).
REQUEST_MODELS = [
    (AccountTypeCreateRequest, "account_type_create_payload"),
    (AccountTypeUpdateRequest, "account_type_update_payload"),
    (CustomerCreateRequest, "customer_create_payload"),
    (CustomerUpdateRequest, "customer_update_payload"),
    (RoleCreateRequest, "role_create_payload"),
    (RoleUpdateRequest, "role_update_payload"),
    (RoleClaimRequest, "role_claim_payload"),
    (RoleClaimsRequest, "role_claims_payload"),
    (RoleFilterRequest, None),
    (RoleUsersMoveRequest, "role_users_move_payload"),
    (RolesCreateRequest, "roles_create_payload"),
    (RoleUpdateItemRequest, "role_update_item_payload"),
    (RolesUpdateRequest, "roles_update_payload"),
    (ClaimRequest, "claim_payload"),
    (StaffCreateRequest, "staff_create_payload"),
    (StaffUpdateRequest, "staff_update_payload"),
    (UserUpdateRequest, "user_update_payload"),
    (UserClaimRequest, "user_claim_payload"),
    (UserClaimsRequest, "user_claims_payload"),
    (UserCreateRequest, "user_create_payload"),
    (UserRoleRequest, "user_role_payload"),
    (UserRoleChangeRequest, "user_role_change_payload"),
    (UserTypeCreateRequest, "user_type_create_payload"),
    (UserTypeUpdateRequest, "user_type_update_payload"),
    (FundAccountRequest, "fund_account_payload"),
    (PaginationRequest, None),
    (TransactionRequest, "transaction_payload"),
    (UserTransactionsRequest, "user_transactions_payload"),
    (TransactionsRequest, None),
    (FundsTransferRequest, "funds_transfer_payload"),
]
REQUEST_MODEL_IDS = [model.__name__ for model, _ in REQUEST_MODELS]
REQUEST_PACKAGE_DIR = Path(inspect.getfile(BaseRequest)).parent
REQUEST_PACKAGE = BaseRequest.__module__.rsplit(".", 1)[0]  # e.g. "Models.Dtos.Request"


@pytest.fixture(params=REQUEST_MODELS, ids=REQUEST_MODEL_IDS)
def model_and_payload(request):
    model, payload_fixture = request.param
    payload = request.getfixturevalue(payload_fixture) if payload_fixture else {}
    return model, payload


def _discover_request_models():
    models = set()
    for path in REQUEST_PACKAGE_DIR.glob("*.py"):
        if path.stem == "__init__":
            continue
        module = importlib.import_module(f"{REQUEST_PACKAGE}.{path.stem}")
        for _, member in inspect.getmembers(module, inspect.isclass):
            if issubclass(member, BaseModel) and member.__module__ == module.__name__ and member is not BaseRequest:
                models.add(member)
    return models


def test_every_request_model_uses_the_shared_base_and_is_covered_here():
    discovered = _discover_request_models()

    assert all(issubclass(model, BaseRequest) for model in discovered)
    assert discovered == {model for model, _ in REQUEST_MODELS}


def test_valid_payload_is_accepted(model_and_payload):
    model, payload = model_and_payload

    assert isinstance(model(**payload), model)


def test_unknown_field_is_rejected(model_and_payload, assert_rejected):
    model, payload = model_and_payload

    assert_rejected(model, {**payload, "unexpected_field": "value"}, "unexpected_field", "extra_forbidden")


def test_request_cannot_be_modified_after_construction(model_and_payload):
    model, payload = model_and_payload
    request = model(**payload)
    field = next(iter(model.model_fields))

    with pytest.raises(ValidationError) as exc_info:
        setattr(request, field, getattr(request, field))

    assert exc_info.value.errors()[0]["type"] == "frozen_instance"


def test_positional_arguments_are_rejected(user_create_payload):
    with pytest.raises(TypeError):
        UserCreateRequest(*user_create_payload.values())


def test_validation_error_is_a_value_error(user_create_payload):
    # main.py reports invalid requests through its `except ValueError` handler.
    with pytest.raises(ValueError):
        UserCreateRequest(**{**user_create_payload, "email": "invalid"})


@pytest.mark.parametrize("model, payload_fixture, field, submitted_value", [
    (UserCreateRequest, "user_create_payload", "password", "Zq9#x"),
    (CustomerCreateRequest, "customer_create_payload", "password", "Zq9#x"),
    (StaffCreateRequest, "staff_create_payload", "password", "Zq9#x" * 20),
    (CustomerUpdateRequest, "customer_update_payload", "password", "Zq9#xSecret"),
    (StaffUpdateRequest, "staff_update_payload", "password", "Zq9#xSecret"),
    (UserUpdateRequest, "user_update_payload", "email", "zq9x-private-address"),
    (FundsTransferRequest, "funds_transfer_payload", "sender_account_number", "Zq9x1234"),
], ids=["user-password", "customer-password", "staff-password", "customer-update-password",
        "staff-update-password", "email", "account-number"])
def test_submitted_values_are_not_echoed_in_error_messages(request, model, payload_fixture, field, submitted_value):
    payload = {**request.getfixturevalue(payload_fixture), field: submitted_value}

    with pytest.raises(ValidationError) as exc_info:
        model(**payload)

    assert field in str(exc_info.value)
    assert submitted_value not in str(exc_info.value)
