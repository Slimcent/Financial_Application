from pydantic import model_validator

from Models.Dtos.Request.base_request import BaseRequest, PositiveId


class RoleUsersMoveRequest(BaseRequest):
    """Move every user of a role (``role_id``) to another role (``new_role_id``) of the same user type, e.g. before
    the role is deactivated or deleted."""

    role_id: PositiveId
    new_role_id: PositiveId

    @model_validator(mode="after")
    def _check_another_role(self) -> "RoleUsersMoveRequest":
        if self.new_role_id == self.role_id:
            raise ValueError("new_role_id must be another role than role_id")
        return self
