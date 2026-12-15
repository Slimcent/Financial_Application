"""Contract of the user service: the user records shared by staff and customers, their user type and their role.

Every user belongs to one user type (customer or staff) and has one role (UserRoles). Every role belongs to one user type
(Roles.UserTypeId), and a user can only have an active role of its own user type: e.g. the customer role for a
customer, the staff, admin or super admin role for a staff member. The user type and the role are selected when the
user is created; a user is never created without a role. Changing a user's role is the role and claim service's job
(IRoleAndClaimService).

Users are created in one place, stage_new_user(): the staff and customer services call it with their record. It builds
the whole user through the user's navigations - the staff or customer record (User.staff / User.customer), the role
(User.user_role) and the claims (User.claims) - and stages only the user, so the caller's single save writes every row
or none. The role and the claims are checked and attached by the role and claim service (dependency injection).

Every method is given the caller's unit of work, which must be active (``async with``). Methods that change data
save their changes through it before they return (one transaction per call). The ``stage_*`` and ``ensure_*``
methods are building blocks for other services: they only check and stage, and the calling service saves.

Errors are raised as the domain errors in Services/Exceptions; the unit of work then rolls back.
"""
import uuid
from abc import ABC, abstractmethod
from typing import Optional, Union

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Models.Dtos.Request.user_update_request import UserUpdateRequest
from Models.Dtos.Request.user_create_request import UserCreateRequest
from Models.Dtos.Response.user_response import UserResponse
from Models.Entities import Customer, Staff, User


class IUserService(ABC):

    @abstractmethod
    async def create_user(self, unit_of_work: IUnitOfWork, request: UserCreateRequest) -> uuid.UUID:
        """Create a user of a user type that has no record of its own (not a staff member or a customer: those are
        created by the staff and customer services), with its role and claims, together; return the user's Id.

        Raises as stage_new_user() does.
        """

    @abstractmethod
    async def stage_new_user(self, unit_of_work: IUnitOfWork, request: UserCreateRequest,
                             record: Optional[Union[Staff, Customer]] = None) -> User:
        """Check a new user and stage it, without saving: the one way users are created. Returns the user, with its
        user type (``user.user_type``), its record, its role (``user.user_role``, with ``.role``) and its claims.

        ``record`` is the new staff or customer record the user's user type requires (a Staff for the staff user type,
        a Customer for the customer user type, None for any other); it is attached through the user's navigation. The
        role - an active role of the user's user type - and the claims of the request are attached by the role and
        claim service. Only the user is staged, so one save writes the user, its record, its role and its claims (and
        whatever else the caller attaches to the user, e.g. a customer's first account) - all of them or none. The
        user's Id is known once the calling service has saved.

        Raises NotFoundError if the user type or the role does not exist; BusinessRuleError if the user type is not
        active, the record does not fit the user type, or the role is not active or does not belong to the user type;
        ConflictError if the email address is in use or a claim is given twice.
        """

    @abstractmethod
    async def toggle_user_active_status(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> bool:
        """Activate an inactive user or deactivate an active one; returns the new status.

        Raises NotFoundError if the user does not exist.
        """

    @abstractmethod
    async def update_user(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID,
                          request: UserUpdateRequest) -> UserResponse:
        """Update a user's names and email address; returns the updated user.

        Raises NotFoundError if the user does not exist, ConflictError if the email address belongs to another
        user.
        """

    @abstractmethod
    async def stage_user_update(self, unit_of_work: IUnitOfWork, user: User, request: UserUpdateRequest) -> User:
        """Check and stage the update of a user loaded through ``unit_of_work``, without saving.

        Raises ConflictError if the email address belongs to another user.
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
