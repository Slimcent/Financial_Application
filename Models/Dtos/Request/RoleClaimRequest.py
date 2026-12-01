from Models.Dtos.Request.base_request import BaseRequest, ClaimType, ClaimValue, PositiveId


class RoleClaimRequest(BaseRequest):
    """A claim of a role, e.g. access to an endpoint: every user with the role has it."""

    role_id: PositiveId
    claim_type: ClaimType
    claim_value: ClaimValue
