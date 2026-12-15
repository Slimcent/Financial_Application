import uuid
from typing import Optional, Union

from sqlalchemy import or_

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Infrastructure.Logging.logger import logger
from Infrastructure.security import hash_password_async
from Models.Constants.app_constants import AppConstants
from Models.Dtos.Request.user_create_request import UserCreateRequest
from Models.Dtos.Request.user_update_request import UserUpdateRequest
from Models.Dtos.Response.user_response import UserResponse
from Models.Entities import Account, Customer, Staff, Transaction, User, UserClaim, UserRole, UserType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   NotFoundError)
from Services.Extensions.exception_handler import (DEFAULT_CONFLICT_MESSAGE, EMAIL_IN_USE_MESSAGE as EMAIL_IN_USE,
                                                   USER_CONFLICT_MESSAGES, save_changes_async)
from Services.Extensions.response_mappers import USER_INCLUDES, to_user_response
from Services.Interfaces.i_role_and_claim_service import IRoleAndClaimService
from Services.Interfaces.i_user_service import IUserService

# The record a user of each user type is created with (through the user's navigation: User.staff / User.customer).
# A user type that is not listed has no record of its own.
RECORD_OF_USER_TYPE: dict[int, type[Union[Staff, Customer]]] = {
    AppConstants.StaffUserTypeId: Staff,
    AppConstants.CustomerUserTypeId: Customer,
}

UserRecord = Union[Staff, Customer]


class UserService(IUserService):
    def __init__(self, role_and_claim_service: IRoleAndClaimService):
        self.role_and_claim_service = role_and_claim_service

    async def create_user(self, unit_of_work: IUnitOfWork, request: UserCreateRequest) -> uuid.UUID:
        user = await self.stage_new_user(unit_of_work, request)
        await save_changes_async(unit_of_work, conflict=DEFAULT_CONFLICT_MESSAGE, conflicts=USER_CONFLICT_MESSAGES)

        logger.info(f"Created user {user.Id}")
        return user.Id

    async def stage_new_user(self, unit_of_work: IUnitOfWork, request: UserCreateRequest,
                             record: Optional[UserRecord] = None) -> User:
        user_type = await self._get_user_type(unit_of_work, request.user_type_id)
        if not user_type.Active:
            raise BusinessRuleError(f"User type {user_type.Id} is not active; no user can be created with it.")
        _ensure_record_of_user_type(user_type, record)

        if await unit_of_work.users.exists_async(User.Email == request.email):
            raise ConflictError(EMAIL_IN_USE)

        # The whole user is built through its navigations - its staff or customer record, its role and its claims -
        # and only the user is staged: one add, and the caller's save writes every row or none.
        user = User(LastName=request.last_name, FirstName=request.first_name, Email=request.email,
                    user_type=user_type)
        if isinstance(record, Staff):
            user.staff = record
        elif isinstance(record, Customer):
            user.customer = record
        # The role (active, of the user's user type) and the claims are checked by the role and claim service.
        await self.role_and_claim_service.stage_user_in_role(unit_of_work, user, request.role_id)
        await self.role_and_claim_service.stage_user_claims(unit_of_work, user, request.claims)

        # Hashed last: a request that is refused costs no hashing.
        user.Password = await hash_password_async(request.password)
        return unit_of_work.users.add_single(user)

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
                          request: UserUpdateRequest) -> UserResponse:
        user = await self._get_user(unit_of_work, user_id)

        await self.stage_user_update(unit_of_work, user, request)
        await save_changes_async(unit_of_work, conflict=EMAIL_IN_USE)

        logger.info(f"Updated user {user_id}")
        return to_user_response(user)

    async def stage_user_update(self, unit_of_work: IUnitOfWork, user: User, request: UserUpdateRequest) -> User:
        if await unit_of_work.users.exists_async(User.Email == request.email, User.Id != user.Id):
            raise ConflictError(EMAIL_IN_USE)

        return unit_of_work.users.update_single(user, {
            "LastName": request.last_name,
            "FirstName": request.first_name,
            "Email": request.email,
        })

    async def delete_user(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        user = await unit_of_work.users.get_by_id_async(user_id, includes=["staff", "customer"])
        if user is None:
            raise NotFoundError(f"User with Id {user_id} does not exist.")

        if user.staff is not None or user.customer is not None:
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


def _ensure_record_of_user_type(user_type: UserType, record: Optional[UserRecord]) -> None:
    """A staff member is created with its staff record and a customer with its customer record - through the staff or
    customer service; a user of another user type has no record."""
    expected = RECORD_OF_USER_TYPE.get(user_type.Id)
    if expected is None:
        if record is not None:
            raise BusinessRuleError(f"A user of user type {user_type.Id} has no {type(record).__name__.lower()} record.")
        return
    if not isinstance(record, expected):
        raise BusinessRuleError(f"A user of user type {user_type.Id} is created with its {expected.__name__.lower()} "
                                f"record, through the {expected.__name__.lower()} service.")
    if record.Id is not None or record.__dict__.get("user") is not None:
        raise BusinessRuleError(f"The {expected.__name__.lower()} record of a new user must be new.")
