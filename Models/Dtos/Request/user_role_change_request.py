from pydantic import model_validator

from Models.Dtos.Request.base_request import BaseRequest, GuidId, PositiveId


class UserRoleChangeRequest(BaseRequest):
    """Move a user from its role (``role_id``) to another role (``new_role_id``). A user always has a role: it is never
    taken away without a new one, so the new role is required."""

    user_id: GuidId
    role_id: PositiveId
    new_role_id: PositiveId

    @model_validator(mode="after")
    def _check_another_role(self) -> "UserRoleChangeRequest":
        if self.new_role_id == self.role_id:
            raise ValueError("new_role_id must be another role than role_id")
        return self
