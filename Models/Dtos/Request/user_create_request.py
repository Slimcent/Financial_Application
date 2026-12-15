from pydantic import Field

from Models.Dtos.Request.base_request import BaseRequest, EmailAddress, Password, PersonName, PositiveId
from Models.Dtos.Request.claim_request import ClaimRequests


class UserCreateRequest(BaseRequest):
    """A new user: the user type (customer or staff) and the role are selected from their lookups, and the user can be
    given claims of its own (in addition to the claims of its role). Whether the user type and the role exist, are
    active and fit each other (Roles.UserTypeId) is checked by the service that creates the user."""

    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
    user_type_id: PositiveId
    role_id: PositiveId
    password: Password = Field(repr=False)
    claims: ClaimRequests = Field(default_factory=list)
