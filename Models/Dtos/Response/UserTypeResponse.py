from Models.Dtos.Response.base_response import BaseResponse, IntegerId


class UserTypeResponse(BaseResponse):
    user_type_id: IntegerId
    name: str
    active: bool
