from typing import Annotated

from pydantic import Field, model_validator

from Models.Dtos.Request.base_request import MAX_BATCH_SIZE, BaseRequest, PositiveId, RoleName


class RoleUpdateItemRequest(BaseRequest):
    """The new name of one role, in a RolesUpdateRequest. The code and the user type of a role never change."""

    role_id: PositiveId
    name: RoleName


class RolesUpdateRequest(BaseRequest):
    """Several roles renamed together (all of them or none); each role once, and no two with the same new name."""

    roles: Annotated[list[RoleUpdateItemRequest], Field(min_length=1, max_length=MAX_BATCH_SIZE)]

    @model_validator(mode="after")
    def _check_distinct_roles_and_names(self) -> "RolesUpdateRequest":
        if len({role.role_id for role in self.roles}) != len(self.roles):
            raise ValueError("roles must not contain the same role twice")
        if len({role.name.casefold() for role in self.roles}) != len(self.roles):
            raise ValueError("roles must not contain the same name twice")
        return self
