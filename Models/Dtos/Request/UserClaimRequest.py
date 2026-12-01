from Models.Dtos.Request.base_request import BaseRequest, ClaimType, ClaimValue, GuidId


class UserClaimRequest(BaseRequest):
    """A claim given to a user in addition to the claims of the user's role, e.g. access to an endpoint."""

    user_id: GuidId
    claim_type: ClaimType
    claim_value: ClaimValue
