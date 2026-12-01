from pydantic import Field, model_validator

from Models.Constants.AppConstants import AppConstants
from Models.Dtos.Request.base_request import (BaseRequest, EmailAddress, Password, PersonName, Position, PositiveId,
                                              check_role_for_user_type)


class StaffCreateRequest(BaseRequest):
    """Staff creation request: creates the user (of the staff user type, with the staff, admin or super admin role)
    and the staff record."""

    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
    position: Position
    user_type_id: PositiveId
    role_id: PositiveId
    password: Password = Field(repr=False)

    @model_validator(mode="after")
    def _check_staff_user_type_and_role(self) -> "StaffCreateRequest":
        check_role_for_user_type(self.user_type_id, self.role_id, expected_user_type_id=AppConstants.StaffUserTypeId)
        return self
