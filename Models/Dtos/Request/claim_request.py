from typing import Annotated

from pydantic import AfterValidator, Field

from Models.Dtos.Request.base_request import MAX_BATCH_SIZE, BaseRequest, ClaimType, ClaimValue


class ClaimRequest(BaseRequest):
    """A claim: its type (e.g. "endpoint") and its value (e.g. the endpoint it gives access to, "GET /api/accounts"),
    both normalised. Used to edit a claim and as an item of the requests that give several claims at once."""

    claim_type: ClaimType
    claim_value: ClaimValue


def _distinct_claims(claims: list[ClaimRequest]) -> list[ClaimRequest]:
    if len({(claim.claim_type, claim.claim_value) for claim in claims}) != len(claims):
        raise ValueError("must not contain the same claim twice")
    return claims


# Several claims at once (compared after normalisation, so "GET /api/x" and "get /API/x" are the same claim): each
# once, at most MAX_BATCH_SIZE.
ClaimRequests = Annotated[list[ClaimRequest], Field(max_length=MAX_BATCH_SIZE), AfterValidator(_distinct_claims)]
NonEmptyClaimRequests = Annotated[ClaimRequests, Field(min_length=1)]
