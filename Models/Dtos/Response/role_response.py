from Models.Dtos.Response.base_response import BaseResponse, IntegerId


class RoleResponse(BaseResponse):
    """A role: its code (stable identifier), its name, the user type whose users can have it and whether it is
    active."""

    role_id: IntegerId
    code: str
    name: str
    user_type_id: IntegerId
    active: bool
