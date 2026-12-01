"""Contract of the user service: the user records shared by staff and customers, their user type and their role.

Every user belongs to one user type (customer or staff) and has one role (UserRoles): a customer has the customer role,
a staff member the staff, admin or super admin role (AppConstants.UserTypeRoleIds). Both are selected in the request
that creates the user.

Every method is given the caller's unit of work, which must be active (``async with``). Methods that change data
save their changes through it before they return (one transaction per call). The ``stage_*`` and ``ensure_*``
methods are building blocks for other services: they only check and stage, and the calling service saves.

Errors are raised as the domain errors in Services/Exceptions; the unit of work then rolls back.
"""
import uuid
from abc import ABC, abstractmethod

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Models.Dtos.Request.UpdateUserRequest import UpdateUserRequest
from Models.Dtos.Request.UserRequest import UserRequest
from Models.Dtos.Request.UserRoleRequest import UserRoleRequest
from Models.Dtos.Response.UserResponse import UserResponse
from Models.Entities import User


class IUserService(ABC):

    @abstractmethod
    async def create_user(self, unit_of_work: IUnitOfWork, request: UserRequest) -> uuid.UUID:
        """Create a user with its user type and its role, together; return the user's Id.

        Raises NotFoundError if the user type or the role does not exist, BusinessRuleError if the user type is not
        active or the role is not one a user of that user type can have, ConflictError if the email address is in
        use.
        """

    @abstractmethod
    async def stage_new_user(self, unit_of_work: IUnitOfWork, request: UserRequest) -> User:
        """Check and stage a new user (password hashed) and its role (UserRoles), without saving; returns the user,
        with its user type (``user.user_type``) and its role (``user.user_role.role``).

        The user's Id is known once the calling service has saved. Raises NotFoundError if the user type or the role
        does not exist, BusinessRuleError if the user type is not active or the role does not fit it, ConflictError
        if the email address is in use.
        """

    @abstractmethod
    async def toggle_user_active_status(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> bool:
        """Activate an inactive user or deactivate an active one; returns the new status.

        Raises NotFoundError if the user does not exist.
        """

    @abstractmethod
    async def update_user(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID,
                          request: UpdateUserRequest) -> UserResponse:
        """Update a user's names and email address; returns the updated user.

        Raises NotFoundError if the user does not exist, ConflictError if the email address belongs to another
        user.
        """

    @abstractmethod
    async def stage_user_update(self, unit_of_work: IUnitOfWork, user: User, request: UpdateUserRequest) -> User:
        """Check and stage the update of a user loaded through ``unit_of_work``, without saving.

        Raises ConflictError if the email address belongs to another user.
        """

    @abstractmethod
    async def change_user_role(self, unit_of_work: IUnitOfWork, request: UserRoleRequest) -> UserResponse:
        """Give a user another role (a user has one role); returns the user with its new role.

        Raises NotFoundError if the user or the role does not exist, BusinessRuleError if the role is not one a user
        of the user's user type can have (e.g. a customer cannot become an admin).
        """

    @abstractmethod
    async def delete_user(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        """Delete a user that has no staff or customer record, no accounts and no transactions, together with its
        role and its claims.

        Raises NotFoundError if the user does not exist, DeleteRestrictedError if it still has a staff or customer
        record (delete it through the staff or customer service), accounts or transactions.
        """

    @abstractmethod
    async def ensure_user_can_be_deleted(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        """Raise DeleteRestrictedError if the user owns accounts or has transactions (as owner or sender)."""

    @abstractmethod
    async def stage_user_deletion(self, unit_of_work: IUnitOfWork, user: User) -> None:
        """Stage the deletion of a user loaded through ``unit_of_work`` together with its role (UserRoles) and its
        claims (UserClaims), which would otherwise keep the user from being deleted; without saving. The calling
        service stages the deletion of the user's staff or customer record first and saves."""
