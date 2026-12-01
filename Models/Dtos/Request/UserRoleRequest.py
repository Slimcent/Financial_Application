from Models.Dtos.Request.base_request import BaseRequest, GuidId, PositiveId


class UserRoleRequest(BaseRequest):
    """The role of a user (a user has one role)."""

    user_id: GuidId
    role_id: PositiveId
