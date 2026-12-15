from Models.Dtos.Request.base_request import BaseRequest, Code, UserTypeName


class UserTypeCreateRequest(BaseRequest):
    """A new user type: its code (a stable identifier that cannot be changed later) and its name."""

    code: Code
    name: UserTypeName
