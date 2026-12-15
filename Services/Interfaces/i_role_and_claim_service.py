"""Contract of the role and claim service: roles, the role of each user, and claims (of roles and of users).

* Roles. Every role belongs to one user type (Roles.UserTypeId) and has a code (a stable identifier, set when the role
  is created and never changed) and a name (which can be changed). Only users of a role's user type can have it; the
  database enforces it too (UserRoles (UserId, UserTypeId) / (RoleId, UserTypeId)). The seeded roles (customer, staff,
  admin, super admin; recognised by their codes) belong to the application: they cannot be deleted or deactivated.
* The role of a user. A user has one role (UserRoles.UserId is unique): it is given when the user is created and can
  be changed, but never taken away without a new one. Only an active role of the user's user type can be given to a
  user.
* Claims. A claim has a type (e.g. "endpoint") and a value (e.g. "GET /api/accounts"), both normalised by the
  requests. A role's claims (RoleClaims) apply to every user with the role; a user's claims (UserClaims) are given to
  the user in addition. A user's effective claims are the active claims of the user's role (when the role and the
  user's role are active) and the user's own active claims. Claims can be deactivated (and activated again) one at a
  time or several at once.

Every method is given the caller's unit of work, which must be active (``async with``). Methods that change data stage
their changes and save them through it once before they return, so each call is one transaction - several roles or
claims are created, changed or deleted together or not at all. Inside a transaction the caller began
(``begin_transaction_async()``), that save only writes into the caller's transaction, which the caller commits or
rolls back. The ``stage_*`` methods are building blocks for the services that create users (through dependency
injection): they check the role or claims and attach them to the user through its navigations (User.user_role,
User.claims), so that staging the user stages them too; the calling service saves.

Errors are raised as the domain errors in Services/Exceptions; the unit of work then rolls back.
"""
import uuid
from abc import ABC, abstractmethod
from collections.abc import Sequence

from Data.Interfaces.i_unit_of_work import IUnitOfWork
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
from Models.Entities import User, UserClaim, UserRole


class IRoleAndClaimService(ABC):

    # ------------------------------------------------------------------------------------------------------
    # Roles
    # ------------------------------------------------------------------------------------------------------

    @abstractmethod
    async def create_role(self, unit_of_work: IUnitOfWork, request: RoleCreateRequest) -> RoleResponse:
        """Create an active role of a user type; returns it with its new Id.

        Raises NotFoundError if the user type does not exist, BusinessRuleError if it is not active, ConflictError if
        the code or the name is in use.
        """

    @abstractmethod
    async def create_roles(self, unit_of_work: IUnitOfWork, request: RolesCreateRequest) -> list[RoleResponse]:
        """Create several roles together (all of them or none); returns them in the order of the request.

        Raises as create_role() does, for any of the roles.
        """

    @abstractmethod
    async def get_role_by_id(self, unit_of_work: IUnitOfWork, role_id: int) -> RoleResponse:
        """The role with this Id. Raises NotFoundError."""

    @abstractmethod
    async def get_roles(self, unit_of_work: IUnitOfWork, request: RoleFilterRequest) -> PagedResponse[RoleResponse]:
        """One page of the roles that match the filter (active or inactive, user type, part of the code or name),
        ordered by Id."""

    @abstractmethod
    async def update_role(self, unit_of_work: IUnitOfWork, role_id: int, request: RoleUpdateRequest) -> RoleResponse:
        """Rename a role (its code and user type never change; seeded roles can be renamed too); returns it.

        Raises NotFoundError, or ConflictError if another role has the name.
        """

    @abstractmethod
    async def update_roles(self, unit_of_work: IUnitOfWork, request: RolesUpdateRequest) -> list[RoleResponse]:
        """Rename several roles together (all of them or none); returns them in the order of the request.

        Raises NotFoundError if a role does not exist, ConflictError if a new name belongs to another role (also one
        of the same request: names cannot be swapped in one call).
        """

    @abstractmethod
    async def toggle_role_active_status(self, unit_of_work: IUnitOfWork, role_id: int) -> bool:
        """Activate an inactive role or deactivate an active one; returns the new status. Only a role that no user has
        can be deactivated (move its users with move_users_to_role() first): a user's role is always active. An
        inactive role cannot be given to users. The role is locked while its status changes.

        Raises NotFoundError, or BusinessRuleError when deactivating a seeded role or a role that users have.
        """

    @abstractmethod
    async def delete_role(self, unit_of_work: IUnitOfWork, role_id: int) -> None:
        """Delete a role that no user has, together with its claims.

        Raises NotFoundError, BusinessRuleError for a seeded role, DeleteRestrictedError if users have the role.
        """

    @abstractmethod
    async def delete_roles(self, unit_of_work: IUnitOfWork, role_ids: Sequence[int]) -> None:
        """Delete several roles together (all of them or none), with their claims.

        Raises InvalidInputError for invalid identifiers (none, more than MAX_BATCH_SIZE, or the same one twice), and
        as delete_role() does, for any of the roles.
        """

    # ------------------------------------------------------------------------------------------------------
    # The role of a user
    # ------------------------------------------------------------------------------------------------------

    @abstractmethod
    async def get_user_role(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> UserRoleResponse:
        """The role of a user (a user has at most one). Raises NotFoundError if the user does not exist or has no
        role."""

    @abstractmethod
    async def get_users_in_role(self, unit_of_work: IUnitOfWork, role_id: int,
                                request: PaginationRequest) -> PagedResponse[UserRoleResponse]:
        """One page of the users who have a role (their UserRoles rows), oldest first. Raises NotFoundError if the
        role does not exist."""

    @abstractmethod
    async def add_user_to_role(self, unit_of_work: IUnitOfWork, request: UserRoleRequest) -> UserRoleResponse:
        """Give a user without a role (e.g. one from before roles were required) the role of the request; returns the
        user's role.

        Raises NotFoundError if the user or the role does not exist, BusinessRuleError if the role is not active or
        does not belong to the user's user type, ConflictError if the user already has a role (see
        change_user_role()).
        """

    @abstractmethod
    async def stage_user_in_role(self, unit_of_work: IUnitOfWork, user: User, role_id: int) -> UserRole:
        """Check the role of a user and stage it, without saving; returns the UserRoles row, with its role.

        For a new user (not saved yet, with its user type set) the row is attached through the user's navigation
        (``user.user_role``): it is written together with the user when the calling service stages the user and
        saves. For a saved user it is staged in the unit of work; whether that user has a role already is the
        caller's to know.

        Raises NotFoundError if the role does not exist, BusinessRuleError if it is not active or does not belong to
        the user's user type.
        """

    @abstractmethod
    async def change_user_role(self, unit_of_work: IUnitOfWork, request: UserRoleChangeRequest) -> UserRoleResponse:
        """Move a user from its role (``role_id``) to another role (``new_role_id``) - the only way to take a role
        from a user, so that a user is never without one; returns the user's role.

        The new role and the user's UserRoles row are locked until the save (or, inside a transaction the caller
        began, until it is committed): changes of the same user at the same time are made one after the other, and
        the second one is refused unless the user has its ``role_id`` by then.

        Raises NotFoundError if the user or the new role does not exist, or the user does not have ``role_id``;
        BusinessRuleError if the new role is not active or does not belong to the user's user type.
        """

    @abstractmethod
    async def move_users_to_role(self, unit_of_work: IUnitOfWork, request: RoleUsersMoveRequest) -> int:
        """Move every user of a role (``role_id``) to another role (``new_role_id``) - e.g. before the role is
        deactivated or deleted - in one save (all of them or none); returns the number of users moved. Both roles are
        locked until the save.

        Raises NotFoundError if a role does not exist, BusinessRuleError if the new role is not active or does not
        belong to the user type of the role.
        """

    # ------------------------------------------------------------------------------------------------------
    # Claims of users
    # ------------------------------------------------------------------------------------------------------

    @abstractmethod
    async def add_user_claim(self, unit_of_work: IUnitOfWork, request: UserClaimRequest) -> UserClaimResponse:
        """Give a user a claim (in addition to the claims of its role); returns it.

        Raises NotFoundError if the user does not exist, ConflictError if the user has the claim already.
        """

    @abstractmethod
    async def add_user_claims(self, unit_of_work: IUnitOfWork,
                              request: UserClaimsRequest) -> list[UserClaimResponse]:
        """Give a user several claims together (all of them or none); returns them in the order of the request.

        Raises as add_user_claim() does, for any of the claims.
        """

    @abstractmethod
    async def stage_user_claims(self, unit_of_work: IUnitOfWork, user: User,
                                claims: Sequence[ClaimRequest]) -> list[UserClaim]:
        """Check and stage claims of a user, without saving; returns the UserClaims rows.

        For a new user (not saved yet) the rows are attached through the user's navigation (``user.claims``) and
        written together with the user. For a saved user they are staged in the unit of work. Raises ConflictError if
        a claim is given twice or the (saved) user has it already.
        """

    @abstractmethod
    async def get_user_claims(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> list[UserClaimResponse]:
        """The claims given to a user itself (not those of its role), ordered by type and value. Raises
        NotFoundError if the user does not exist."""

    @abstractmethod
    async def get_effective_user_claims(self, unit_of_work: IUnitOfWork, user_id: uuid.UUID) -> list[ClaimResponse]:
        """Every claim a user has: the active claims of the user's role (when the role and the user's role are
        active) and the user's own active claims, each claim once, ordered by type and value. Raises NotFoundError if
        the user does not exist."""

    @abstractmethod
    async def update_user_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID,
                                request: ClaimRequest) -> UserClaimResponse:
        """Change the type and value of a user's claim; returns it.

        Raises NotFoundError if the claim does not exist, ConflictError if the user has that claim already.
        """

    @abstractmethod
    async def toggle_user_claim_active_status(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> bool:
        """Activate an inactive claim of a user or deactivate an active one (an inactive claim does not count for the
        user); returns the new status. Raises NotFoundError."""

    @abstractmethod
    async def deactivate_user_claims(self, unit_of_work: IUnitOfWork,
                                     claim_ids: Sequence[uuid.UUID]) -> list[UserClaimResponse]:
        """Deactivate several claims of users together (all of them or none; claims already inactive stay so);
        returns them in the order of ``claim_ids``.

        Raises InvalidInputError for invalid identifiers (none, more than MAX_BATCH_SIZE, or the same one twice),
        NotFoundError if a claim does not exist.
        """

    @abstractmethod
    async def activate_user_claims(self, unit_of_work: IUnitOfWork,
                                   claim_ids: Sequence[uuid.UUID]) -> list[UserClaimResponse]:
        """Activate several claims of users together; see deactivate_user_claims()."""

    @abstractmethod
    async def delete_user_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> None:
        """Take a claim from a user. Raises NotFoundError."""

    # ------------------------------------------------------------------------------------------------------
    # Claims of roles
    # ------------------------------------------------------------------------------------------------------

    @abstractmethod
    async def add_role_claim(self, unit_of_work: IUnitOfWork, request: RoleClaimRequest) -> RoleClaimResponse:
        """Give a role a claim (every user with the role has it); returns it.

        Raises NotFoundError if the role does not exist, ConflictError if the role has the claim already.
        """

    @abstractmethod
    async def add_role_claims(self, unit_of_work: IUnitOfWork,
                              request: RoleClaimsRequest) -> list[RoleClaimResponse]:
        """Give a role several claims together (all of them or none); returns them in the order of the request.

        Raises as add_role_claim() does, for any of the claims.
        """

    @abstractmethod
    async def get_role_claims(self, unit_of_work: IUnitOfWork, role_id: int) -> list[RoleClaimResponse]:
        """The claims of a role, ordered by type and value. Raises NotFoundError if the role does not exist."""

    @abstractmethod
    async def update_role_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID,
                                request: ClaimRequest) -> RoleClaimResponse:
        """Change the type and value of a role's claim; returns it.

        Raises NotFoundError if the claim does not exist, ConflictError if the role has that claim already.
        """

    @abstractmethod
    async def toggle_role_claim_active_status(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> bool:
        """Activate an inactive claim of a role or deactivate an active one (an inactive claim does not count for the
        users with the role); returns the new status. Raises NotFoundError."""

    @abstractmethod
    async def deactivate_role_claims(self, unit_of_work: IUnitOfWork,
                                     claim_ids: Sequence[uuid.UUID]) -> list[RoleClaimResponse]:
        """Deactivate several claims of roles together (all of them or none; claims already inactive stay so);
        returns them in the order of ``claim_ids``.

        Raises InvalidInputError for invalid identifiers (none, more than MAX_BATCH_SIZE, or the same one twice),
        NotFoundError if a claim does not exist.
        """

    @abstractmethod
    async def activate_role_claims(self, unit_of_work: IUnitOfWork,
                                   claim_ids: Sequence[uuid.UUID]) -> list[RoleClaimResponse]:
        """Activate several claims of roles together; see deactivate_role_claims()."""

    @abstractmethod
    async def delete_role_claim(self, unit_of_work: IUnitOfWork, claim_id: uuid.UUID) -> None:
        """Take a claim from a role. Raises NotFoundError."""
