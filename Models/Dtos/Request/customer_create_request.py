from pydantic import Field

from Models.Dtos.Request.base_request import Address, BaseRequest, EmailAddress, Password, PersonName, PositiveId


class CustomerCreateRequest(BaseRequest):
    """Customer creation request: creates the user, its role, the customer record and the customer's first account.
    The customer service gives the user the customer user type; ``role_id`` is an active role of the customer user
    type (e.g. the customer role, or a customer role added later), which the service checks."""

    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
    address: Address
    account_type_id: PositiveId
    role_id: PositiveId
    password: Password = Field(repr=False)
