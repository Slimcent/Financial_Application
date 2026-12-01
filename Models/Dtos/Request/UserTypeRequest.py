from Models.Dtos.Request.base_request import BaseRequest, UserTypeName


class UserTypeRequest(BaseRequest):
    name: UserTypeName
