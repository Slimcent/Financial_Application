from pydantic import Field, model_validator

from Models.Constants.AppConstants import AppConstants
from Models.Dtos.Request.base_request import (Address, BaseRequest, EmailAddress, Password, PersonName, PositiveId,
                                              check_role_for_user_type)


class CustomerRequest(BaseRequest):
    """Customer creation request: creates the user (of the customer user type, with the customer role), the customer
    record and the customer's first account."""

    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
    address: Address
    account_type_id: PositiveId
    user_type_id: PositiveId
    role_id: PositiveId
    password: Password = Field(repr=False)

    @model_validator(mode="after")
    def _check_customer_user_type_and_role(self) -> "CustomerRequest":
        check_role_for_user_type(self.user_type_id, self.role_id,
                                 expected_user_type_id=AppConstants.CustomerUserTypeId)
        return self
