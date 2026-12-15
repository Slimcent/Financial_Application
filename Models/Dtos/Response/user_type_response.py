from Models.Dtos.Response.base_response import BaseResponse, IntegerId


class UserTypeResponse(BaseResponse):
    user_type_id: IntegerId
    code: str
    name: str
    active: bool
