"""RoleFilterRequest (Models/Dtos/Request/role_filter_request.py): one page of roles, filtered."""
import pytest

from Models.Dtos.Request.role_filter_request import RoleFilterRequest


def test_no_filter_is_one_page_of_every_role():
    request = RoleFilterRequest()

    assert (request.active, request.user_type_id, request.search_term, request.page, request.page_size) == \
           (None, None, None, 1, 10)


def test_every_filter_is_accepted():
    request = RoleFilterRequest(active=False, user_type_id=2, search_term="  admin ", page=2, page_size=5)

    assert (request.active, request.user_type_id, request.search_term, request.page, request.page_size) == \
           (False, 2, "admin", 2, 5)


@pytest.mark.parametrize("value", ["true", 1, "yes"], ids=["text", "int", "word"])
def test_active_must_be_a_boolean(value, assert_rejected):
    assert_rejected(RoleFilterRequest, {"active": value}, "active")


@pytest.mark.parametrize("value", [0, -1, 2_147_483_648, "1", 2.0, True],
                         ids=["zero", "negative", "above-mysql-int-max", "text", "float", "bool"])
def test_invalid_user_type_id_is_rejected(value, assert_rejected):
    # None is valid here: it means any user type.
    assert_rejected(RoleFilterRequest, {"user_type_id": value}, "user_type_id")


def test_page_size_is_limited(assert_rejected):
    assert_rejected(RoleFilterRequest, {"page_size": 51}, "page_size", "less_than_equal")
