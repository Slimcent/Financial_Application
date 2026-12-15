from Models.Dtos.Response.base_response import BaseResponse, GuidId


class UserClaimResponse(BaseResponse):
    """A claim given to a user in addition to the claims of the user's role."""

    claim_id: GuidId
    user_id: GuidId
    claim_type: str
    claim_value: str
    active: bool
