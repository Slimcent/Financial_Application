from Models.Dtos.Request.base_request import BaseRequest, Code, PositiveId, RoleName


class RoleCreateRequest(BaseRequest):
    """A new role: its code (a stable identifier that cannot be changed later), its name and the user type whose
    users can have it."""

    code: Code
    name: RoleName
    user_type_id: PositiveId
