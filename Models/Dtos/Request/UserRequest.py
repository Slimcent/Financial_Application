from pydantic import Field, model_validator

from Models.Dtos.Request.base_request import (BaseRequest, EmailAddress, Password, PersonName, PositiveId,
                                              check_role_for_user_type)


class UserRequest(BaseRequest):
    """A new user: the user type (customer or staff) and the role are selected from their lookups; the role must be
    one a user of that user type can have."""

    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
    user_type_id: PositiveId
    role_id: PositiveId
    password: Password = Field(repr=False)

    @model_validator(mode="after")
    def _check_role_for_user_type(self) -> "UserRequest":
        check_role_for_user_type(self.user_type_id, self.role_id)
        return self
