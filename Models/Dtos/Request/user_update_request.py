from Models.Dtos.Request.base_request import BaseRequest, EmailAddress, PersonName


class UserUpdateRequest(BaseRequest):
    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
