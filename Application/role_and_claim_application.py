from Data.Interfaces.i_unit_of_work import UnitOfWorkFactory
from Infrastructure.Logging.logger import logger
from Models.Dtos.Request.role_claim_request import RoleClaimRequest
from Models.Dtos.Request.role_create_request import RoleCreateRequest
from Models.Dtos.Request.role_filter_request import RoleFilterRequest
from Models.Dtos.Request.role_update_request import RoleUpdateRequest
from Services.Exceptions.domain_exceptions import ServiceError
from Services.Interfaces.i_role_and_claim_service import IRoleAndClaimService


class RoleAndClaimApplication:
    """Demo workflows of the role and claim service, run from main.py (no API endpoints yet)."""

    def __init__(self, unit_of_work_factory: UnitOfWorkFactory, role_and_claim_service: IRoleAndClaimService):
        self.unit_of_work_factory = unit_of_work_factory
        self.service = role_and_claim_service

    async def run_application(self):
        await self.get_roles()
        # await self.create_role("AUDITOR", "Auditor", 2)  # 2: AppConstants.StaffUserTypeId
        # await self.rename_role(5, "Internal Auditor")
        # await self.toggle_role_active_status(5)
        # await self.add_role_claim(3, "endpoint", "DELETE /api/users")  # 3: AppConstants.AdminRoleId
        # await self.get_role_claims(3)
        # await self.delete_role(5)

    async def get_roles(self, active: bool | None = None, user_type_id: int | None = None):
        logger.info("Fetching roles...")
        async with self.unit_of_work_factory() as unit_of_work:
            page = await self.service.get_roles(unit_of_work, RoleFilterRequest(active=active,
                                                                                user_type_id=user_type_id))

        for role in page.items:
            print(f"Id: {role.role_id}, Code: {role.code}, Name: {role.name}, User Type Id: {role.user_type_id}, "
                  f"Active: {role.active}")
        print(f"{len(page.items)} of {page.total_count} roles")
        print()
        return page

    async def create_role(self, code: str, name: str, user_type_id: int):
        """``code`` is the role's stable identifier (e.g. "AUDITOR"); it cannot be changed later. ``user_type_id``: the
        user type whose users can have the role (see AppConstants)."""
        logger.info(f"Creating role {code} for user type {user_type_id}")
        try:
            async with self.unit_of_work_factory() as unit_of_work:
                role = await self.service.create_role(unit_of_work, RoleCreateRequest(code=code, name=name,
                                                                                      user_type_id=user_type_id))
        except ServiceError as error:
            logger.warning(f"Role was not created: {error.message}")
            return None

        print(f"Role created - Id: {role.role_id}, Code: {role.code}, Name: {role.name}")
        return role

    async def rename_role(self, role_id: int, name: str):
        try:
            async with self.unit_of_work_factory() as unit_of_work:
                role = await self.service.update_role(unit_of_work, role_id, RoleUpdateRequest(name=name))
        except ServiceError as error:
            logger.warning(f"Role {role_id} was not renamed: {error.message}")
            return None

        print(f"Role {role.role_id} is now named {role.name}")
        return role

    async def toggle_role_active_status(self, role_id: int):
        try:
            async with self.unit_of_work_factory() as unit_of_work:
                active = await self.service.toggle_role_active_status(unit_of_work, role_id)
        except ServiceError as error:
            logger.warning(f"The status of role {role_id} was not changed: {error.message}")
            return None

        print(f"Role {role_id} active: {active}")
        return active

    async def delete_role(self, role_id: int):
        try:
            async with self.unit_of_work_factory() as unit_of_work:
                await self.service.delete_role(unit_of_work, role_id)
        except ServiceError as error:
            logger.warning(f"Role {role_id} was not deleted: {error.message}")
            return False

        print(f"Role {role_id} deleted")
        return True

    async def add_role_claim(self, role_id: int, claim_type: str, claim_value: str):
        try:
            async with self.unit_of_work_factory() as unit_of_work:
                claim = await self.service.add_role_claim(unit_of_work, RoleClaimRequest(
                    role_id=role_id, claim_type=claim_type, claim_value=claim_value))
        except ServiceError as error:
            logger.warning(f"The claim was not given to role {role_id}: {error.message}")
            return None

        print(f"Role {role_id} has claim {claim.claim_type} '{claim.claim_value}'")
        return claim

    async def get_role_claims(self, role_id: int):
        try:
            async with self.unit_of_work_factory() as unit_of_work:
                claims = await self.service.get_role_claims(unit_of_work, role_id)
        except ServiceError as error:
            logger.warning(error.message)
            return None

        for claim in claims:
            print(f"{claim.claim_type}: {claim.claim_value} (active: {claim.active})")
        print()
        return claims
