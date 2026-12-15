from Models.Dtos.Request.base_request import BaseRequest, GuidId
from Models.Dtos.Request.claim_request import NonEmptyClaimRequests


class UserClaimsRequest(BaseRequest):
    """Several claims given to one user at once (in addition to the claims of the user's role); each claim once."""

    user_id: GuidId
    claims: NonEmptyClaimRequests
