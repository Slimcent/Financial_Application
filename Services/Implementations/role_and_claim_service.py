import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import and_, func, inspect as sa_inspect, or_

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Data.Seed.lookup_seed import is_seeded
from Infrastructure.Logging.logger import logger
from Models.Dtos.Request.base_request import GuidIds, PositiveIds
from Models.Dtos.Request.claim_request import ClaimRequest
from Models.Dtos.Request.pagination_request import PaginationRequest
from Models.Dtos.Request.role_claim_request import RoleClaimRequest
from Models.Dtos.Request.role_claims_request import RoleClaimsRequest
from Models.Dtos.Request.role_create_request import RoleCreateRequest
from Models.Dtos.Request.role_filter_request import RoleFilterRequest
from Models.Dtos.Request.role_update_request import RoleUpdateRequest
from Models.Dtos.Request.roles_create_request import RolesCreateRequest
from Models.Dtos.Request.role_users_move_request import RoleUsersMoveRequest
from Models.Dtos.Request.roles_update_request import RolesUpdateRequest
from Models.Dtos.Request.user_claim_request import UserClaimRequest
from Models.Dtos.Request.user_claims_request import UserClaimsRequest
from Models.Dtos.Request.user_role_change_request import UserRoleChangeRequest
from Models.Dtos.Request.user_role_request import UserRoleRequest
from Models.Dtos.Response.claim_response import ClaimResponse
from Models.Dtos.Response.paged_response import PagedResponse
from Models.Dtos.Response.role_claim_response import RoleClaimResponse
from Models.Dtos.Response.role_response import RoleResponse
from Models.Dtos.Response.user_claim_response import UserClaimResponse
from Models.Dtos.Response.user_role_response import UserRoleResponse
from Models.Entities import Role, RoleClaim, User, UserClaim, UserRole, UserType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   InvalidInputError, NotFoundError)
from Services.Extensions.exception_handler import save_changes_async, validated
from Services.Extensions.response_mappers import (to_role_claim_response, to_role_response, to_user_claim_response,
                                                  to_user_role_response)
from Services.Interfaces.i_role_and_claim_service import IRoleAndClaimService

# Unique constraints the role and claim operations can violate (names from NAMING_CONVENTION, see the migrations),
# with the messages of the conflicts they report.
ROLE_CONFLICTS = {
    "uq_Roles_Code": "A role with this code already exists.",
    "uq_Roles_Name": "A role with this name already exists.",
}
USER_ROLE_CONFLICTS = {"uq_UserRoles_UserId": "The user already has a role."}
USER_CLAIM_CONFLICTS = {"uq_UserClaims_UserId_ClaimType_ClaimValue": "The user has this claim already."}
ROLE_CLAIM_CONFLICTS = {"uq_RoleClaims_RoleId_ClaimType_ClaimValue": "The role has this claim already."}
ROLE_CONFLICT_MESSAGE = "The role conflicts with an existing role."
ROLE_IN_USE_MESSAGE = "The role is still given to users."

# Roles listed in the order they were created; claims by type and value.
ROLE_ORDER = (Role.Id,)
USER_CLAIM_ORDER = (UserClaim.ClaimType, UserClaim.ClaimValue)
ROLE_CLAIM_ORDER = (RoleClaim.ClaimType, RoleClaim.ClaimValue)

# (claim type, claim value)
Claim = tuple[str, str]


class RoleAndClaimService(IRoleAndClaimService):

    # ------------------------------------------------------------------------------------------------------
    # Roles
    # ------------------------------------------------------------------------------------------------------

    async def create_role(self, unit_of_work: IUnitOfWork, request: RoleCreateRequest) -> RoleResponse:
        return (await self._create_roles_async(unit_of_work, [request]))[0]

    async def create_roles(self, unit_of_work: IUnitOfWork, request: RolesCreateRequest) -> list[RoleResponse]:
        return await self._create_roles_async(unit_of_work, request.roles)

    async def get_role_by_id(self, unit_of_work: IUnitOfWork, role_id: int) -> RoleResponse:
        return to_role_response(await self._get_role(unit_of_work, role_id))

    async def get_roles(self, unit_of_work: IUnitOfWork, request: RoleFilterRequest) -> PagedResponse[RoleResponse]:
        criteria: list[Any] = []
        if request.active is not None:
            criteria.append(Role.Active.is_(request.active))
        if request.user_type_id is not None:
            criteria.append(Role.UserTypeId == request.user_type_id)
        if request.search_term is not None:
            # autoescape: % and _ in the search term are matched literally, not as wildcards.
            criteria.append(or_(Role.Code.icontains(request.search_term, autoescape=True),
                                Role.Name.icontains(request.search_term, autoescape=True)))

        page = await unit_of_work.roles.get_range_async(*criteria, page=request.page, page_size=request.page_size,
                                                        order_by=ROLE_ORDER)

        logger.info(f"Retrieved {len(page.items)} of {page.total_count} roles.")
        return PagedResponse[RoleResponse](total_count=page.total_count, page=page.page, page_size=page.page_size,
                                           items=[to_role_response(role) for role in page.items])

    async def update_role(self, unit_of_work: IUnitOfWork, role_id: int, request: RoleUpdateRequest) -> RoleResponse:
        role = await self._get_role(unit_of_work, role_id)
        await self._ensure_names_free(unit_of_work, {role.Id: request.name})

        # Only the name: the code and the user type of a role never change.
        unit_of_work.roles.update_single(role, {"Name": request.name})
        await save_changes_async(unit_of_work, conflict=ROLE_CONFLICT_MESSAGE, conflicts=ROLE_CONFLICTS)

        logger.info(f"Renamed role {role_id}.")
        return to_role_response(role)

    async def update_roles(self, unit_of_work: IUnitOfWork, request: RolesUpdateRequest) -> list[RoleResponse]:
        roles = await self._get_roles(unit_of_work, [item.role_id for item in request.roles])
        new_names = {item.role_id: item.name for item in request.roles}
        await self._ensure_names_free(unit_of_work, new_names)

        # One save: every role is renamed, or none is.
        for role_id, name in new_names.items():
            unit_of_work.roles.update_single(roles[role_id], {"Name": name})
        await save_changes_async(unit_of_work, conflict=ROLE_CONFLICT_MESSAGE, conflicts=ROLE_CONFLICTS)

        logger.info(f"Renamed {len(new_names)} roles.")
        return [to_role_response(roles[item.role_id]) for item in request.roles]

    async def toggle_role_active_status(self, unit_of_work: IUnitOfWork, role_id: int) -> bool:
        # Locked, so two toggles of the same role at the same time cannot both read the old status, and a role that is
        # being given to a user (change_user_role, move_users_to_role, add_user_to_role lock it too) waits.
        role = await unit_of_work.roles.get_by_id_async(role_id, for_update=True)
        if role is None:
            raise NotFoundError(f"Role with Id {role_id} does not exist.")
        if role.Active:
            if is_seeded(role):
                raise BusinessRuleError(f"Role '{role.Name}' is one of the application's own roles and cannot be "
                                        f"deactivated.")
            # Only a role nobody has can be deactivated: a user always has an active role.
            users = await unit_of_work.user_roles.count_async(UserRole.RoleId == role_id)
            if users:
                raise BusinessRuleError(f"Role '{role.Name}' is given to {users} user(s) and cannot be deactivated; "
                                        f"move them to another role first.")

        new_status = not role.Active
        unit_of_work.roles.update_single(role, {"Active": new_status})
        await save_changes_async(unit_of_work, failed=f"The status of role {role_id} could not be changed.")

        logger.info(f"Role {role_id} active status changed to {new_status}.")
        return new_status

    async def delete_role(self, unit_of_work: IUnitOfWork, role_id: int) -> None:
        await self._delete_roles_async(unit_of_work, [role_id])

    async def delete_roles(self, unit_of_work: IUnitOfWork, role_ids: Sequence[int]) -> None:
        await self._delete_roles_async(unit_of_work, validated(PositiveIds, list(role_ids), "role ids"))

    # ------------------------------------------------------------------------------------------------------
    # The role of a user
    # ------------------------------------------------------------------------------------------------------

    async def get_user_role(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> UserRoleResponse:
        user = await self._get_user(unit_of_work, user_id, includes=["user_role.role"])
        if user.user_role is None:
            raise NotFoundError(f"User {user_id} has no role.")

        return to_user_role_response(user.user_role)

    async def get_users_in_role(self, unit_of_work: IUnitOfWork, role_id: int,
                                request: PaginationRequest) -> PagedResponse[UserRoleResponse]:
        role = await self._get_role(unit_of_work, role_id)

        criteria: list[Any] = [UserRole.RoleId == role_id]
        if request.search_term is not None:
            term = request.search_term
            criteria.append(UserRole.user.has(or_(User.FirstName.icontains(term, autoescape=True),
                                                  User.LastName.icontains(term, autoescape=True),
                                                  User.Email.icontains(term, autoescape=True))))
        page = await unit_of_work.user_roles.get_range_async(*criteria, page=request.page,
                                                             page_size=request.page_size,
                                                             order_by=[UserRole.CreatedAt])

        return PagedResponse[UserRoleResponse](total_count=page.total_count, page=page.page, page_size=page.page_size,
                                               items=[to_user_role_response(user_role, role)
                                                      for user_role in page.items])

    async def add_user_to_role(self, unit_of_work: IUnitOfWork, request: UserRoleRequest) -> UserRoleResponse:
        # The role is locked until the save: it cannot be deactivated meanwhile (see toggle_role_active_status).
        await self._get_role(unit_of_work, request.role_id, for_update=True)
        user = await self._get_user(unit_of_work, request.user_id, includes=["user_role"])
        if user.user_role is not None:
            if user.user_role.RoleId == request.role_id:
                raise ConflictError(f"User {request.user_id} already has role {request.role_id}.")
            raise ConflictError(f"User {request.user_id} already has a role; a user has one role. Change the user's "
                                f"role instead.")

        user_role = await self.stage_user_in_role(unit_of_work, user, request.role_id)
        await save_changes_async(unit_of_work, conflicts=USER_ROLE_CONFLICTS)

        logger.info(f"User {request.user_id} now has role {request.role_id}.")
        return to_user_role_response(user_role)

    async def stage_user_in_role(self, unit_of_work: IUnitOfWork, user: User, role_id: int) -> UserRole:
        role = await self._get_role(unit_of_work, role_id)
        user_type_id = _user_type_id_of(user)
        _ensure_role_can_be_given(role, user_type_id)

        # UserTypeId: with UserId and RoleId, the database checks that the user and the role share the user type.
        user_role = UserRole(role=role, UserTypeId=user_type_id)
        state = sa_inspect(user)
        if state.key is None:
            # A new user: through its navigation. Staging the user stages its role (one add writes both, and the
            # user's Id, assigned when it is written, reaches UserRoles.UserId).
            user.user_role = user_role
            return user_role
        if "user_role" in state.dict:
            user_role.user = user  # a saved user loaded with its role: user.user_role shows the new one
        else:
            # A saved user whose role was not loaded: linked by its Id. (Setting the relationship would have to load
            # the user's current role first, which an async session cannot do implicitly.)
            user_role.UserId = user.Id
        return unit_of_work.user_roles.add_single(user_role)

    async def change_user_role(self, unit_of_work: IUnitOfWork, request: UserRoleChangeRequest) -> UserRoleResponse:
        user = await self._get_user(unit_of_work, request.user_id)
        # Locks (SELECT ... FOR UPDATE), held by the unit of work's database transaction until the save commits: the new
        # role first (it cannot be deactivated meanwhile), then the user's UserRoles row. Two changes of one user at the
        # same time are therefore made one after the other: the second sees the first one's role and is refused
        # unless its role_id is that role. (Roles are always locked before UserRoles rows, so the role operations
        # cannot deadlock each other.)
        new_role = await self._get_role(unit_of_work, request.new_role_id, for_update=True)
        _ensure_role_can_be_given(new_role, user.UserTypeId)
        user_role = await unit_of_work.user_roles.get_single_async(UserRole.UserId == request.user_id,
                                                                   for_update=True)
        if user_role is None or user_role.RoleId != request.role_id:
            raise NotFoundError(f"User {request.user_id} does not have role {request.role_id}.")

        # The same UserRoles row gets the new role, in one save: the user is never without a role. Its user type stays
        # (the new role is of the user's user type).
        unit_of_work.user_roles.update_single(user_role, {"role": new_role})
        await save_changes_async(unit_of_work, conflicts=USER_ROLE_CONFLICTS)

        logger.info(f"User {request.user_id} moved from role {request.role_id} to role {request.new_role_id}.")
        return to_user_role_response(user_role, new_role)

    async def move_users_to_role(self, unit_of_work: IUnitOfWork, request: RoleUsersMoveRequest) -> int:
        # Both roles are locked, in Id order (so two moves between the same roles cannot deadlock): neither can be
        # deactivated or deleted meanwhile.
        roles = {role.Id: role for role in await unit_of_work.roles.get_range_async(
            Role.Id.in_([request.role_id, request.new_role_id]), order_by=ROLE_ORDER, for_update=True)}
        missing = [role_id for role_id in (request.role_id, request.new_role_id) if role_id not in roles]
        if missing:
            raise NotFoundError(f"Roles with Id {', '.join(map(str, missing))} do not exist.")
        role, new_role = roles[request.role_id], roles[request.new_role_id]
        _ensure_role_can_be_given(new_role, role.UserTypeId)

        # Every UserRoles row of the role gets the new role, in one save (the rows are loaded and changed in batches
        # when the unit of work saves): all the users move, or none does. Their user type stays.
        unit_of_work.user_roles.update_range(UserRole.RoleId == role.Id, values={"RoleId": new_role.Id})
        result = await save_changes_async(unit_of_work, conflicts=USER_ROLE_CONFLICTS)

        logger.info(f"Moved {result.updated} user(s) from role {role.Id} to role {new_role.Id}.")
        return result.updated

    # ------------------------------------------------------------------------------------------------------
    # Claims of users
    # ------------------------------------------------------------------------------------------------------

    async def add_user_claim(self, unit_of_work: IUnitOfWork, request: UserClaimRequest) -> UserClaimResponse:
        claim = ClaimRequest(claim_type=request.claim_type, claim_value=request.claim_value)
        return (await self._add_user_claims_async(unit_of_work, request.user_id, [claim]))[0]

    async def add_user_claims(self, unit_of_work: IUnitOfWork,
                              request: UserClaimsRequest) -> list[UserClaimResponse]:
        return await self._add_user_claims_async(unit_of_work, request.user_id, request.claims)

    async def stage_user_claims(self, unit_of_work: IUnitOfWork, user: User,
                                claims: Sequence[ClaimRequest]) -> list[UserClaim]:
        pairs = [(claim.claim_type, claim.claim_value) for claim in claims]
        if len(set(pairs)) != len(pairs):
            raise ConflictError("The same claim is given twice.")
        new_claims = [UserClaim(ClaimType=claim_type, ClaimValue=claim_value) for claim_type, claim_value in pairs]
        if not new_claims:
            return []

        if sa_inspect(user).key is None:
            # A new user: through its navigation; staging the user stages its claims.
            user.claims = [*user.__dict__.get("claims", []), *new_claims]
            return new_claims

        taken = await unit_of_work.user_claims.get_range_async(UserClaim.UserId == user.Id,
                                                               _any_claim(UserClaim, pairs))
        if taken:
            raise ConflictError(f"The user has these claims already: {_claims(taken)}.")
        for claim in new_claims:
            claim.UserId = user.Id
        return unit_of_work.user_claims.add_range(new_claims)

    async def get_user_claims(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> list[UserClaimResponse]:
        await self._get_user(unit_of_work, user_id)
        claims = await unit_of_work.user_claims.get_range_async(UserClaim.UserId == user_id, order_by=USER_CLAIM_ORDER)

        return [to_user_claim_response(claim) for claim in claims]

    async def get_effective_user_claims(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> list[ClaimResponse]:
        user = await self._get_user(unit_of_work, user_id, includes=["user_role.role"])

        # (claim type, claim value) -> [from the role, from the user]
        sources: dict[Claim, list[bool]] = {}
        user_role = user.user_role
        if user_role is not None and user_role.Active and user_role.role.Active:
            for claim in await unit_of_work.role_claims.get_range_async(RoleClaim.RoleId == user_role.RoleId,
                                                                        RoleClaim.Active.is_(True)):
                sources.setdefault((claim.ClaimType, claim.ClaimValue), [False, False])[0] = True
        for claim in await unit_of_work.user_claims.get_range_async(UserClaim.UserId == user_id,
                                                                    UserClaim.Active.is_(True)):
            sources.setdefault((claim.ClaimType, claim.ClaimValue), [False, False])[1] = True

        return [ClaimResponse(claim_type=claim_type, claim_value=claim_value, from_role=from_role, from_user=from_user)
                for (claim_type, claim_value), (from_role, from_user) in sorted(sources.items())]

    async def update_user_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID,
                                request: ClaimRequest) -> UserClaimResponse:
        claim = await unit_of_work.user_claims.get_by_id_async(claim_id)
        if claim is None:
            raise NotFoundError(f"User claim with Id {claim_id} does not exist.")
        if await unit_of_work.user_claims.exists_async(UserClaim.UserId == claim.UserId, UserClaim.Id != claim_id,
                                                       _is_claim(UserClaim, request.claim_type, request.claim_value)):
            raise ConflictError(USER_CLAIM_CONFLICTS["uq_UserClaims_UserId_ClaimType_ClaimValue"])

        unit_of_work.user_claims.update_single(claim, {"ClaimType": request.claim_type,
                                                       "ClaimValue": request.claim_value})
        await save_changes_async(unit_of_work, conflicts=USER_CLAIM_CONFLICTS)

        logger.info(f"Changed claim {claim_id} of user {claim.UserId}.")
        return to_user_claim_response(claim)

    async def toggle_user_claim_active_status(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> bool:
        claim = await unit_of_work.user_claims.get_by_id_async(claim_id, for_update=True)
        if claim is None:
            raise NotFoundError(f"User claim with Id {claim_id} does not exist.")

        new_status = not claim.Active
        unit_of_work.user_claims.update_single(claim, {"Active": new_status})
        await save_changes_async(unit_of_work, failed=f"The status of user claim {claim_id} could not be changed.")

        logger.info(f"User claim {claim_id} active status changed to {new_status}.")
        return new_status

    async def deactivate_user_claims(self, unit_of_work: IUnitOfWork,
                                     claim_ids: Sequence[uuid.UUID]) -> list[UserClaimResponse]:
        claims = await self._set_claims_active_async(unit_of_work, UserClaim, claim_ids, active=False)
        return [to_user_claim_response(claim) for claim in claims]

    async def activate_user_claims(self, unit_of_work: IUnitOfWork,
                                   claim_ids: Sequence[uuid.UUID]) -> list[UserClaimResponse]:
        claims = await self._set_claims_active_async(unit_of_work, UserClaim, claim_ids, active=True)
        return [to_user_claim_response(claim) for claim in claims]

    async def delete_user_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> None:
        claim = await unit_of_work.user_claims.get_by_id_async(claim_id)
        if claim is None:
            raise NotFoundError(f"User claim with Id {claim_id} does not exist.")

        unit_of_work.user_claims.delete_single(claim)
        await save_changes_async(unit_of_work)

        logger.info(f"Deleted claim {claim_id} of user {claim.UserId}.")

    # ------------------------------------------------------------------------------------------------------
    # Claims of roles
    # ------------------------------------------------------------------------------------------------------

    async def add_role_claim(self, unit_of_work: IUnitOfWork, request: RoleClaimRequest) -> RoleClaimResponse:
        claim = (request.claim_type, request.claim_value)
        return (await self._add_role_claims_async(unit_of_work, request.role_id, [claim]))[0]

    async def add_role_claims(self, unit_of_work: IUnitOfWork,
                              request: RoleClaimsRequest) -> list[RoleClaimResponse]:
        claims = [(claim.claim_type, claim.claim_value) for claim in request.claims]
        return await self._add_role_claims_async(unit_of_work, request.role_id, claims)

    async def get_role_claims(self, unit_of_work: IUnitOfWork, role_id: int) -> list[RoleClaimResponse]:
        await self._get_role(unit_of_work, role_id)
        claims = await unit_of_work.role_claims.get_range_async(RoleClaim.RoleId == role_id, order_by=ROLE_CLAIM_ORDER)

        return [to_role_claim_response(claim) for claim in claims]

    async def update_role_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID,
                                request: ClaimRequest) -> RoleClaimResponse:
        claim = await unit_of_work.role_claims.get_by_id_async(claim_id)
        if claim is None:
            raise NotFoundError(f"Role claim with Id {claim_id} does not exist.")
        if await unit_of_work.role_claims.exists_async(RoleClaim.RoleId == claim.RoleId, RoleClaim.Id != claim_id,
                                                       _is_claim(RoleClaim, request.claim_type, request.claim_value)):
            raise ConflictError(ROLE_CLAIM_CONFLICTS["uq_RoleClaims_RoleId_ClaimType_ClaimValue"])

        unit_of_work.role_claims.update_single(claim, {"ClaimType": request.claim_type,
                                                       "ClaimValue": request.claim_value})
        await save_changes_async(unit_of_work, conflicts=ROLE_CLAIM_CONFLICTS)

        logger.info(f"Changed claim {claim_id} of role {claim.RoleId}.")
        return to_role_claim_response(claim)

    async def toggle_role_claim_active_status(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> bool:
        claim = await unit_of_work.role_claims.get_by_id_async(claim_id, for_update=True)
        if claim is None:
            raise NotFoundError(f"Role claim with Id {claim_id} does not exist.")

        new_status = not claim.Active
        unit_of_work.role_claims.update_single(claim, {"Active": new_status})
        await save_changes_async(unit_of_work, failed=f"The status of role claim {claim_id} could not be changed.")

        logger.info(f"Role claim {claim_id} active status changed to {new_status}.")
        return new_status

    async def deactivate_role_claims(self, unit_of_work: IUnitOfWork,
                                     claim_ids: Sequence[uuid.UUID]) -> list[RoleClaimResponse]:
        claims = await self._set_claims_active_async(unit_of_work, RoleClaim, claim_ids, active=False)
        return [to_role_claim_response(claim) for claim in claims]

    async def activate_role_claims(self, unit_of_work: IUnitOfWork,
                                   claim_ids: Sequence[uuid.UUID]) -> list[RoleClaimResponse]:
        claims = await self._set_claims_active_async(unit_of_work, RoleClaim, claim_ids, active=True)
        return [to_role_claim_response(claim) for claim in claims]

    async def delete_role_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> None:
        claim = await unit_of_work.role_claims.get_by_id_async(claim_id)
        if claim is None:
            raise NotFoundError(f"Role claim with Id {claim_id} does not exist.")

        unit_of_work.role_claims.delete_single(claim)
        await save_changes_async(unit_of_work)

        logger.info(f"Deleted claim {claim_id} of role {claim.RoleId}.")

    # ------------------------------------------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------------------------------------------

    async def _create_roles_async(self, unit_of_work: IUnitOfWork,
                                  requests: Sequence[RoleCreateRequest]) -> list[RoleResponse]:
        await self._ensure_user_types_active(unit_of_work, {request.user_type_id for request in requests})
        await self._ensure_codes_free(unit_of_work, [request.code for request in requests])
        # New roles have no Id yet: keyed by their position, any role that has one of the names holds it.
        await self._ensure_names_free(unit_of_work, {-position: request.name
                                                     for position, request in enumerate(requests, start=1)})

        # One save: every role is created, or none is. New roles are active.
        roles = unit_of_work.roles.add_range([Role(Code=request.code, Name=request.name,
                                                   UserTypeId=request.user_type_id) for request in requests])
        await save_changes_async(unit_of_work, conflict=ROLE_CONFLICT_MESSAGE, conflicts=ROLE_CONFLICTS)

        logger.info(f"Created roles {', '.join(str(role.Id) for role in roles)}.")
        return [to_role_response(role) for role in roles]

    async def _delete_roles_async(self, unit_of_work: IUnitOfWork, role_ids: Sequence[int]) -> None:
        roles = await self._get_roles(unit_of_work, role_ids)

        seeded = [role for role in roles.values() if is_seeded(role)]
        if seeded:
            raise BusinessRuleError(f"{_names(seeded)}: the application's own roles cannot be deleted.")
        if await unit_of_work.user_roles.exists_async(UserRole.RoleId.in_(role_ids)):
            in_use = [role for role in roles.values()
                      if await unit_of_work.user_roles.exists_async(UserRole.RoleId == role.Id)]
            raise DeleteRestrictedError(f"{_names(in_use)}: still given to users; a role can only be deleted once no "
                                        f"user has it.")

        # A role's claims refer to it (ON DELETE RESTRICT): they are deleted with it, first. One save for all.
        unit_of_work.role_claims.delete_range(RoleClaim.RoleId.in_(role_ids))
        unit_of_work.roles.delete_range(list(roles.values()))
        await save_changes_async(unit_of_work, restricted=ROLE_IN_USE_MESSAGE)

        logger.info(f"Deleted roles {', '.join(map(str, role_ids))} and their claims.")

    async def _add_user_claims_async(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID,
                                     claims: Sequence[ClaimRequest]) -> list[UserClaimResponse]:
        user = await self._get_user(unit_of_work, user_id)
        added = await self.stage_user_claims(unit_of_work, user, claims)
        await save_changes_async(unit_of_work, conflicts=USER_CLAIM_CONFLICTS)

        logger.info(f"Gave user {user_id} {len(added)} claim(s).")
        return [to_user_claim_response(claim) for claim in added]

    async def _add_role_claims_async(self, unit_of_work: IUnitOfWork, role_id: int,
                                     claims: Sequence[Claim]) -> list[RoleClaimResponse]:
        await self._get_role(unit_of_work, role_id)
        taken = await unit_of_work.role_claims.get_range_async(RoleClaim.RoleId == role_id,
                                                               _any_claim(RoleClaim, claims))
        if taken:
            raise ConflictError(f"The role has these claims already: {_claims(taken)}.")

        added = unit_of_work.role_claims.add_range([RoleClaim(RoleId=role_id, ClaimType=claim_type,
                                                              ClaimValue=claim_value)
                                                    for claim_type, claim_value in claims])
        await save_changes_async(unit_of_work, conflicts=ROLE_CLAIM_CONFLICTS)

        logger.info(f"Gave role {role_id} {len(added)} claim(s).")
        return [to_role_claim_response(claim) for claim in added]

    @staticmethod
    async def _set_claims_active_async(unit_of_work: IUnitOfWork, model: type[Any], claim_ids: Sequence[uuid.UUID],
                                       *, active: bool) -> list[Any]:
        """Activate or deactivate several claims of users (UserClaim) or roles (RoleClaim) in one save: every claim
        must exist, and either all of them change or none does."""
        claim_ids = validated(GuidIds, list(claim_ids), "claim ids")
        repository = unit_of_work.get_repository(model)
        claims = {claim.Id: claim for claim in await repository.get_range_async(model.Id.in_(claim_ids),
                                                                                for_update=True)}
        missing = [str(claim_id) for claim_id in claim_ids if claim_id not in claims]
        if missing:
            owner = "User" if model is UserClaim else "Role"
            raise NotFoundError(f"{owner} claims with Id {', '.join(missing)} do not exist.")

        for claim in claims.values():
            if claim.Active != active:
                repository.update_single(claim, {"Active": active})
        await save_changes_async(unit_of_work, failed="The status of the claims could not be changed.")

        logger.info(f"{'Activated' if active else 'Deactivated'} {len(claims)} {model.__tablename__} rows.")
        return [claims[claim_id] for claim_id in claim_ids]

    @staticmethod
    async def _get_role(unit_of_work: IUnitOfWork, role_id: int, *, for_update: bool = False) -> Role:
        role = await unit_of_work.roles.get_by_id_async(role_id, for_update=for_update)
        if role is None:
            raise NotFoundError(f"Role with Id {role_id} does not exist.")
        return role

    @staticmethod
    async def _get_roles(unit_of_work: IUnitOfWork, role_ids: Sequence[int]) -> dict[int, Role]:
        """The roles with these Ids, by Id; NotFoundError names the ones that do not exist."""
        roles = {role.Id: role for role in await unit_of_work.roles.get_range_async(Role.Id.in_(role_ids))}
        missing = [role_id for role_id in role_ids if role_id not in roles]
        if missing:
            raise NotFoundError(f"Roles with Id {', '.join(map(str, missing))} do not exist.")
        return roles

    @staticmethod
    async def _get_user(unit_of_work: IUnitOfWork, user_id: uuid.UUID, includes: Sequence[str] = ()) -> User:
        user = await unit_of_work.users.get_by_id_async(user_id, includes=includes)
        if user is None:
            raise NotFoundError(f"User with Id {user_id} does not exist.")
        return user

    @staticmethod
    async def _ensure_user_types_active(unit_of_work: IUnitOfWork, user_type_ids: Iterable[int]) -> None:
        user_type_ids = sorted(user_type_ids)
        user_types = {user_type.Id: user_type for user_type in
                      await unit_of_work.user_types.get_range_async(UserType.Id.in_(user_type_ids))}
        missing = [user_type_id for user_type_id in user_type_ids if user_type_id not in user_types]
        if missing:
            raise NotFoundError(f"User type with Id {', '.join(map(str, missing))} does not exist.")
        inactive = [user_type_id for user_type_id in user_type_ids if not user_types[user_type_id].Active]
        if inactive:
            raise BusinessRuleError(f"User type {', '.join(map(str, inactive))} is not active; no role can be created "
                                    f"for it.")

    @staticmethod
    async def _ensure_codes_free(unit_of_work: IUnitOfWork, codes: Sequence[str]) -> None:
        taken = await unit_of_work.roles.get_range_async(Role.Code.in_(codes), order_by=ROLE_ORDER)
        if taken:
            raise ConflictError(f"These role codes are already in use: {', '.join(repr(role.Code) for role in taken)}.")

    @staticmethod
    async def _ensure_names_free(unit_of_work: IUnitOfWork, names: dict[Any, str]) -> None:
        """``names``: the name each role is to have, by the role's Id (a key no role has for a new role). A name is
        taken when another role has it - also one renamed in the same call, so names cannot be swapped in one call -
        compared without regard to case, as MySQL compares them (SQLite would not)."""
        wanted = {name.lower(): role_id for role_id, name in names.items()}
        holders = await unit_of_work.roles.get_range_async(func.lower(Role.Name).in_(list(wanted)),
                                                           order_by=ROLE_ORDER)
        taken = [holder for holder in holders if wanted.get(holder.Name.lower()) != holder.Id]
        if taken:
            raise ConflictError(f"These role names are already in use: {', '.join(repr(role.Name) for role in taken)}.")


def _user_type_id_of(user: User) -> int:
    """The user type of a user: its UserTypeId, or - for a new user not saved yet - the user type it was given."""
    if user.UserTypeId is not None:
        return user.UserTypeId
    user_type = user.__dict__.get("user_type")
    if user_type is None:
        raise InvalidInputError("The user has no user type.")
    return user_type.Id


def _ensure_role_can_be_given(role: Role, user_type_id: int) -> None:
    if not role.Active:
        raise BusinessRuleError(f"Role {role.Id} is not active; it cannot be given to users.")
    if role.UserTypeId != user_type_id:
        raise BusinessRuleError(f"Role {role.Id} is not a role a user of user type {user_type_id} can have.")


def _is_claim(model: Any, claim_type: str, claim_value: str) -> Any:
    return and_(model.ClaimType == claim_type, model.ClaimValue == claim_value)


def _any_claim(model: Any, claims: Sequence[Claim]) -> Any:
    return or_(*(_is_claim(model, claim_type, claim_value) for claim_type, claim_value in claims))


def _names(roles: Iterable[Role]) -> str:
    return ", ".join(f"Role '{role.Name}'" for role in roles)


def _claims(claims: Iterable[Any]) -> str:
    return ", ".join(f"{claim.ClaimType} '{claim.ClaimValue}'" for claim in claims)
