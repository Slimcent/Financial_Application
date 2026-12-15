"""Contract of the staff service: staff members (a user of the staff user type with one of the roles of that user type,
e.g. staff, admin or super admin, and a staff record).

Every method is given the caller's unit of work, which must be active (``async with``). Methods that change data
save their changes through it before they return: each is one transaction, so a staff member, its user and the
user's role are always created or deleted together. Errors are raised as the domain errors in Services/Exceptions.
"""
import uuid
from abc import ABC, abstractmethod

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Models.Dtos.Request.staff_create_request import StaffCreateRequest
from Models.Dtos.Request.staff_update_request import StaffUpdateRequest
from Models.Dtos.Response.user_response import UserResponse


class IStaffService(ABC):

    @abstractmethod
    async def create_staff(self, unit_of_work: IUnitOfWork, request: StaffCreateRequest) -> UserResponse:
        """Create the user (of the staff user type, set by the service, with the request's role) and its staff
        record; returns the new staff member.

        Raises NotFoundError if the user type or the role does not exist, BusinessRuleError if the user type is not
        active or the role does not belong to the staff user type, ConflictError if the email address is in use.
        """

    @abstractmethod
    async def get_all_staff(self, unit_of_work: IUnitOfWork) -> list[UserResponse]:
        """Every staff member, ordered by last and first name."""

    @abstractmethod
    async def get_staff_by_id(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> UserResponse:
        """The staff member with this user Id. Raises NotFoundError."""

    @abstractmethod
    async def toggle_staff_active_status(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> bool:
        """Activate or deactivate a staff member's user; returns the new status. Raises NotFoundError."""

    @abstractmethod
    async def update_staff(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID,
                           request: StaffUpdateRequest) -> UserResponse:
        """Update the position and the user details together; returns the updated staff member.

        Raises NotFoundError, or ConflictError if the email address belongs to another user.
        """

    @abstractmethod
    async def delete_staff(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        """Delete the staff record, its user and the user's role and claims together.

        Raises NotFoundError, or DeleteRestrictedError if the user has accounts or transactions.
        """
