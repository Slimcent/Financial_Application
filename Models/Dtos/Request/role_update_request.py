from Models.Dtos.Request.base_request import BaseRequest, RoleName


class RoleUpdateRequest(BaseRequest):
    """Rename a role. The code and the user type of a role are not changed by this request."""

    name: RoleName
