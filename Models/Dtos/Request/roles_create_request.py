from typing import Annotated

from pydantic import Field, model_validator

from Models.Dtos.Request.base_request import MAX_BATCH_SIZE, BaseRequest
from Models.Dtos.Request.role_create_request import RoleCreateRequest


class RolesCreateRequest(BaseRequest):
    """Several new roles, created together (all of them or none); codes and names must differ from each other."""

    roles: Annotated[list[RoleCreateRequest], Field(min_length=1, max_length=MAX_BATCH_SIZE)]

    @model_validator(mode="after")
    def _check_distinct_codes_and_names(self) -> "RolesCreateRequest":
        if len({role.code for role in self.roles}) != len(self.roles):
            raise ValueError("roles must not contain the same code twice")
        if len({role.name.casefold() for role in self.roles}) != len(self.roles):
            raise ValueError("roles must not contain the same name twice")
        return self
