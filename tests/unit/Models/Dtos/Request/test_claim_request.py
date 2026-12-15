"""ClaimRequest (Models/Dtos/Request/claim_request.py): a claim's type and value, normalised to one canonical form."""
import pytest

from Models.Dtos.Request.base_request import normalise_claim_value
from Models.Dtos.Request.claim_request import ClaimRequest


def test_valid_request_is_accepted(claim_payload):
    assert ClaimRequest(**claim_payload).model_dump() == claim_payload


@pytest.mark.parametrize("field", ["claim_type", "claim_value"])
def test_missing_field_is_rejected(claim_payload, field, omit, assert_rejected):
    assert_rejected(ClaimRequest, omit(claim_payload, field), field, "missing")


@pytest.mark.parametrize("field", ["claim_type", "claim_value"])
def test_blank_claim_text_is_rejected(claim_payload, field, blank_value, assert_rejected):
    assert_rejected(ClaimRequest, {**claim_payload, field: blank_value}, field)


@pytest.mark.parametrize("field, maximum", [("claim_type", 100), ("claim_value", 255)])
def test_claim_length_limits(claim_payload, field, maximum, assert_rejected):
    assert len(getattr(ClaimRequest(**{**claim_payload, field: "x" * maximum}), field)) == maximum
    assert_rejected(ClaimRequest, {**claim_payload, field: "x" * (maximum + 1)}, field, "string_too_long")


@pytest.mark.parametrize("field, value", [("claim_type", 5), ("claim_value", None), ("claim_value", b"GET /")])
def test_claim_text_must_be_a_string(claim_payload, field, value, assert_rejected):
    assert_rejected(ClaimRequest, {**claim_payload, field: value}, field, "string_type")


@pytest.mark.parametrize("raw, expected", [
    ("GET /api/accounts", "GET /api/accounts"),
    (" get  /API/Accounts/ ", "GET /api/accounts"),      # method upper case, path lower case, no trailing "/"
    ("Delete /", "DELETE /"),                             # the root path keeps its "/"
    ("post /api//", "POST /api"),
    ("Options /API", "OPTIONS /api"),
    ("Accounts.Read", "accounts.read"),                   # not an endpoint with a method: lower case
    ("  view   all  accounts ", "view all accounts"),     # whitespace collapsed
    ("FETCH /api/accounts", "fetch /api/accounts"),       # not an HTTP method: a name
    ("GET /api/x extra", "get /api/x extra"),             # three words: a name
], ids=["canonical", "endpoint", "root", "double-slash", "options", "name", "whitespace", "unknown-method",
        "three-words"])
def test_claim_value_is_normalised(claim_payload, raw, expected):
    assert ClaimRequest(**{**claim_payload, "claim_value": raw}).claim_value == expected


@pytest.mark.parametrize("raw", [" Endpoint ", "ENDPOINT", "endpoint"])
def test_claim_type_is_normalised(claim_payload, raw):
    assert ClaimRequest(**{**claim_payload, "claim_type": raw}).claim_type == "endpoint"


@pytest.mark.parametrize("value", ["GET /api/accounts", "accounts.read", "DELETE /"])
def test_normalising_twice_changes_nothing(value):
    # The canonical form is stable: authorisation can normalise an endpoint again and compare.
    assert normalise_claim_value(normalise_claim_value(value)) == normalise_claim_value(value)
