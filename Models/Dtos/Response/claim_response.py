from Models.Dtos.Response.base_response import BaseResponse


class ClaimResponse(BaseResponse):
    """A claim a user has - through the user's role (``from_role``), given to the user itself (``from_user``), or
    both."""

    claim_type: str
    claim_value: str
    from_role: bool
    from_user: bool
