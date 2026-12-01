import uuid

from sqlalchemy import or_

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Infrastructure.Logging.logger import logger
from Infrastructure.Security import hash_password_async
from Models.Dtos.Request.UpdateUserRequest import UpdateUserRequest
from Models.Dtos.Request.UserRequest import UserRequest
from Models.Dtos.Request.UserRoleRequest import UserRoleRequest
from Models.Dtos.Request.base_request import check_role_for_user_type
from Models.Dtos.Response.UserResponse import UserResponse
from Models.Entities import Account, Role, Transaction, User, UserClaim, UserRole, UserType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   NotFoundError)
from Services.Extensions.exception_handler import EMAIL_IN_USE_MESSAGE as EMAIL_IN_USE, save_changes_async
from Services.Extensions.response_mappers import USER_INCLUDES, to_user_response
from Services.Interfaces.i_user_service import IUserService

# Unique constraints the user operations can violate (names from NAMING_CONVENTION, see the migrations).
USER_ROLE_CONSTRAINT = "uq_UserRoles_UserId"
CONFLICT_MESSAGES = {USER_ROLE_CONSTRAINT: "The user already has a role."}


class UserService(IUserService):

    async def create_user(self, unit_of_work: IUnitOfWork, request: UserRequest) -> uuid.UUID:
        user = await self.stage_new_user(unit_of_work, request)
        await save_changes_async(unit_of_work, conflict=EMAIL_IN_USE, conflicts=CONFLICT_MESSAGES)

        logger.info(f"Created user {user.Id}")
        return user.Id

    async def stage_new_user(self, unit_of_work: IUnitOfWork, request: UserRequest) -> User:
        user_type = await self._get_user_type(unit_of_work, request.user_type_id)
        if not user_type.Active:
            raise BusinessRuleError(f"User type {user_type.Id} is not active; no user can be created with it.")
        role = await self._get_role(unit_of_work, request.role_id)
        _ensure_role_fits_user_type(user_type.Id, role.Id)

        if await unit_of_work.users.exists_async(User.Email == request.email):
            raise ConflictError(EMAIL_IN_USE)

        # The user and its role are staged together: the caller's save writes both or neither.
        user = unit_of_work.users.add_single(User(
            LastName=request.last_name,
            FirstName=request.first_name,
            Email=request.email,
            user_type=user_type,
            Password=await hash_password_async(request.password),
        ))
        unit_of_work.user_roles.add_single(UserRole(user=user, role=role))
        return user

    async def toggle_user_active_status(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> bool:
        # Locked, so two toggles of the same user at the same time cannot both read the old status.
        user = await unit_of_work.users.get_by_id_async(user_id, for_update=True)
        if user is None:
            raise NotFoundError(f"User with Id {user_id} does not exist.")

        new_status = not user.Active
        unit_of_work.users.update_single(user, {"Active": new_status})
        await save_changes_async(unit_of_work, failed=f"The status of user {user_id} could not be changed.")

        logger.info(f"User {user_id} active status changed to {new_status}.")
        return new_status

    async def update_user(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID,
                          request: UpdateUserRequest) -> UserResponse:
        user = await self._get_user(unit_of_work, user_id)

        await self.stage_user_update(unit_of_work, user, request)
        await save_changes_async(unit_of_work, conflict=EMAIL_IN_USE)

        logger.info(f"Updated user {user_id}")
        return to_user_response(user)

    async def stage_user_update(self, unit_of_work: IUnitOfWork, user: User, request: UpdateUserRequest) -> User:
        if await unit_of_work.users.exists_async(User.Email == request.email, User.Id != user.Id):
            raise ConflictError(EMAIL_IN_USE)

        return unit_of_work.users.update_single(user, {
            "LastName": request.last_name,
            "FirstName": request.first_name,
            "Email": request.email,
        })

    async def change_user_role(self, unit_of_work: IUnitOfWork, request: UserRoleRequest) -> UserResponse:
        user = await self._get_user(unit_of_work, request.user_id)
        role = await self._get_role(unit_of_work, request.role_id)
        _ensure_role_fits_user_type(user.UserTypeId, role.Id)

        if user.user_role is None:
            unit_of_work.user_roles.add_single(UserRole(user=user, role=role))
        else:
            unit_of_work.user_roles.update_single(user.user_role, {"role": role})
        await save_changes_async(unit_of_work, conflicts=CONFLICT_MESSAGES)

        logger.info(f"User {request.user_id} now has role {role.Id}")
        return to_user_response(user)

    async def delete_user(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        user = await unit_of_work.users.get_by_id_async(user_id, includes=["Staff", "customer"])
        if user is None:
            raise NotFoundError(f"User with Id {user_id} does not exist.")

        if user.Staff is not None or user.customer is not None:
            raise DeleteRestrictedError(f"User {user_id} has a staff or customer record; delete the staff member or "
                                        f"the customer instead.")
        await self.ensure_user_can_be_deleted(unit_of_work, user_id)

        await self.stage_user_deletion(unit_of_work, user)
        await save_changes_async(unit_of_work, restricted=f"User {user_id} is still referenced by other records.")
        logger.info(f"Deleted user {user_id}")

    async def ensure_user_can_be_deleted(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        if await unit_of_work.accounts.exists_async(Account.UserId == user_id):
            raise DeleteRestrictedError(f"User {user_id} has accounts and cannot be deleted.")

        if await unit_of_work.transactions.exists_async(or_(Transaction.UserId == user_id,
                                                            Transaction.SenderId == user_id)):
            raise DeleteRestrictedError(f"User {user_id} has transactions and cannot be deleted.")

    async def stage_user_deletion(self, unit_of_work: IUnitOfWork, user: User) -> None:
        # The user's claims and role refer to the user (ON DELETE RESTRICT): they are deleted first, in this order.
        unit_of_work.user_claims.delete_range(UserClaim.UserId == user.Id)
        unit_of_work.user_roles.delete_range(UserRole.UserId == user.Id)
        unit_of_work.users.delete_single(user)

    @staticmethod
    async def _get_user(unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> User:
        user = await unit_of_work.users.get_by_id_async(user_id, includes=USER_INCLUDES)
        if user is None:
            raise NotFoundError(f"User with Id {user_id} does not exist.")
        return user

    @staticmethod
    async def _get_user_type(unit_of_work: IUnitOfWork, user_type_id: int) -> UserType:
        user_type = await unit_of_work.user_types.get_by_id_async(user_type_id)
        if user_type is None:
            raise NotFoundError(f"User type with Id {user_type_id} does not exist.")
        return user_type

    @staticmethod
    async def _get_role(unit_of_work: IUnitOfWork, role_id: int) -> Role:
        role = await unit_of_work.roles.get_by_id_async(role_id)
        if role is None:
            raise NotFoundError(f"Role with Id {role_id} does not exist.")
        return role


def _ensure_role_fits_user_type(user_type_id: int, role_id: int) -> None:
    """The rule the user creation requests check (check_role_for_user_type), checked again for the values the service
    works with - e.g. a role change, whose request does not carry the user type."""
    try:
        check_role_for_user_type(user_type_id, role_id)
    except ValueError:
        raise BusinessRuleError(f"Role {role_id} is not a role a user of user type {user_type_id} can have.") from None
