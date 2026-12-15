from pydantic import Field

from Models.Dtos.Request.base_request import BaseRequest, EmailAddress, Password, PersonName, Position, PositiveId
from Models.Dtos.Request.claim_request import ClaimRequests


class StaffCreateRequest(BaseRequest):
    """Staff creation request: creates the user, its role, its staff record and its claims (if any). The staff service
    gives the user the staff user type; ``role_id`` is an active role of the staff user type (e.g. staff, admin or
    super admin), which the service checks."""

    last_name: PersonName
    first_name: PersonName
    email: EmailAddress
    position: Position
    role_id: PositiveId
    password: Password = Field(repr=False)
    claims: ClaimRequests = Field(default_factory=list)
