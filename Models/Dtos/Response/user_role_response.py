from typing import Optional

from Models.Dtos.Response.base_response import BaseResponse, GuidId, IntegerId


class UserRoleResponse(BaseResponse):
    """The role of a user; ``role_name`` when the role was loaded."""

    user_role_id: GuidId
    user_id: GuidId
    role_id: IntegerId
    role_name: Optional[str] = None
    active: bool
