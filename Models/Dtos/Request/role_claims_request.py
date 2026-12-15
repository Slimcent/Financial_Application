from Models.Dtos.Request.base_request import BaseRequest, PositiveId
from Models.Dtos.Request.claim_request import NonEmptyClaimRequests


class RoleClaimsRequest(BaseRequest):
    """Several claims given to one role at once (every user with the role has them); each claim once."""

    role_id: PositiveId
    claims: NonEmptyClaimRequests
