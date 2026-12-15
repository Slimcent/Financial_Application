from Models.Dtos.Request.base_request import BaseRequest, UserTypeName


class UserTypeUpdateRequest(BaseRequest):
    """Rename a user type. The code of a user type is not changed by this request."""

    name: UserTypeName
