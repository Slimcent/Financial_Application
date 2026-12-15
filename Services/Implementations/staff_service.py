import uuid
from collections.abc import Sequence

from sqlalchemy.orm import joinedload, selectinload

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Infrastructure.Logging.logger import logger
from Models.Constants.app_constants import AppConstants
from Models.Dtos.Request.staff_create_request import StaffCreateRequest
from Models.Dtos.Request.staff_update_request import StaffUpdateRequest
from Models.Dtos.Request.user_update_request import UserUpdateRequest
from Models.Dtos.Request.user_create_request import UserCreateRequest
from Models.Dtos.Response.user_response import UserResponse
from Models.Entities import Staff, User, UserRole
from Services.Exceptions.domain_exceptions import NotFoundError
from Services.Extensions.exception_handler import (EMAIL_IN_USE_MESSAGE as EMAIL_IN_USE, USER_CONFLICT_MESSAGES,
                                                   save_changes_async)
from Services.Extensions.response_mappers import USER_INCLUDES, to_staff_response, to_user_response
from Services.Interfaces.i_staff_service import IStaffService
from Services.Interfaces.i_user_service import IUserService

# What the staff responses read: the staff member's user, the user's user type and its role.
STAFF_INCLUDES = tuple(f"user.{include}" for include in USER_INCLUDES)

# The same objects for a list of staff that is sorted through a join on Users: the users (with their user types and
# roles) are loaded by a separate query (SELECT ... IN), so Users is not joined a second time for loading.
STAFF_LIST_INCLUDES = (
    selectinload(Staff.user).options(joinedload(User.user_type), joinedload(User.user_role).joinedload(UserRole.role)),
)


STAFF_CONFLICT_MESSAGE = "The staff data conflicts with existing data."


class StaffService(IStaffService):
    def __init__(self, user_service: IUserService):
        self.user_service = user_service

    async def create_staff(self, unit_of_work: IUnitOfWork, request: StaffCreateRequest) -> UserResponse:
        # A staff member is a user of the staff user type; the request selects one of that user type's active roles
        # (e.g. staff, admin or super admin) and any claims of its own, which the role and claim service checks.
        user_request = UserCreateRequest(
            first_name=request.first_name,
            last_name=request.last_name,
            email=request.email,
            password=request.password,
            user_type_id=AppConstants.StaffUserTypeId,
            role_id=request.role_id,
            claims=request.claims,
        )

        # The staff record goes with the user (User.staff), like its role and claims: the user service stages the user
        # only, and this one save writes all of them or none.
        staff = Staff(Position=request.position)
        user = await self.user_service.stage_new_user(unit_of_work, user_request, staff)
        await save_changes_async(unit_of_work, conflict=STAFF_CONFLICT_MESSAGE, conflicts=USER_CONFLICT_MESSAGES)

        logger.info(f"Created staff {staff.Id} for user {user.Id}")
        return to_user_response(user, staff=staff)

    async def get_all_staff(self, unit_of_work: IUnitOfWork) -> list[UserResponse]:
        # Joined for sorting only; the related objects come from STAFF_LIST_INCLUDES.
        statement = unit_of_work.staff.query().join(Staff.user).order_by(User.LastName, User.FirstName)
        staff_members = await unit_of_work.staff.get_range_async(statement, includes=STAFF_LIST_INCLUDES)

        logger.info(f"Retrieved {len(staff_members)} staff.")
        return [to_staff_response(staff) for staff in staff_members]

    async def get_staff_by_id(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> UserResponse:
        return to_staff_response(await self._get_staff(unit_of_work, user_id, STAFF_INCLUDES))

    async def toggle_staff_active_status(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> bool:
        if not await unit_of_work.staff.exists_async(Staff.UserId == user_id):
            raise NotFoundError(f"Staff with User Id {user_id} does not exist.")

        return await self.user_service.toggle_user_active_status(unit_of_work, user_id)

    async def update_staff(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID,
                           request: StaffUpdateRequest) -> UserResponse:
        user_update_request = UserUpdateRequest(
            last_name=request.last_name,
            first_name=request.first_name,
            email=request.email,
        )

        staff = await self._get_staff(unit_of_work, user_id, STAFF_INCLUDES)

        # The position and the user details are saved together.
        await self.user_service.stage_user_update(unit_of_work, staff.user, user_update_request)
        unit_of_work.staff.update_single(staff, {"Position": request.position})
        await save_changes_async(unit_of_work, conflict=EMAIL_IN_USE)

        logger.info(f"Updated staff with User Id {user_id}")
        return to_staff_response(staff)

    async def delete_staff(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> None:
        staff = await self._get_staff(unit_of_work, user_id, ("user",))
        await self.user_service.ensure_user_can_be_deleted(unit_of_work, user_id)

        # The staff record, the user's claims and role, and the user are deleted together (the staff row first).
        unit_of_work.staff.delete_single(staff)
        await self.user_service.stage_user_deletion(unit_of_work, staff.user)
        await save_changes_async(unit_of_work,
                                 restricted=f"Staff with User Id {user_id} is still referenced by other records.")

        logger.info(f"Deleted staff with User Id {user_id}")

    @staticmethod
    async def _get_staff(unit_of_work: IUnitOfWork, user_id: uuid.UUID, includes: Sequence[str]) -> Staff:
        staff = await unit_of_work.staff.get_single_async(Staff.UserId == user_id, includes=includes)
        if staff is None:
            raise NotFoundError(f"Staff with User Id {user_id} does not exist.")
        return staff
