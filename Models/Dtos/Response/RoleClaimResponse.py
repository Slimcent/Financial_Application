from Models.Dtos.Response.base_response import BaseResponse, GuidId, IntegerId


class RoleClaimResponse(BaseResponse):
    """A claim of a role: every user with the role has it."""

    claim_id: GuidId
    role_id: IntegerId
    claim_type: str
    claim_value: str
    active: bool
