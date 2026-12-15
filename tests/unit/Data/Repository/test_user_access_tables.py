"""The user access tables - UserTypes, Roles, UserRoles, UserClaims, RoleClaims - and the Users, Staff and Customers rows
that depend on them, through the repositories of a unit of work on SQLite: the relationships between them and the
constraints the database enforces.

The `bank` rows (tests/unit/Data/conftest.py): customers Ada, Ben and Cy (customer user type, customer role) and staff
member Dee (staff user type, staff role). `persisted` reads what is committed, through a connection of its own.
"""
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from Models.Constants.app_constants import AppConstants
from Models.Entities import Customer, Role, RoleClaim, Staff, User, UserClaim, UserRole, UserType

# SQLAlchemy warnings point at ORM misuse (e.g. an object that will not be saved), so they fail the tests; only
# SQLite's note that it stores DECIMAL as a floating point number is expected.
pytestmark = [pytest.mark.asyncio,
              pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning"),
              pytest.mark.filterwarnings("ignore:Dialect sqlite\\+aiosqlite does \\*not\\* support Decimal")]

MISSING_USER_ID = uuid.UUID(int=404)
MISSING_ID = 99


def _new_user(bank, email="example20@example.com", user_type="Customer", **values):
    return User(LastName="Quinn", FirstName="Eve", Email=email, UserTypeId=bank.user_type_ids[user_type],
                Password="hash", **values)


def _claim(model, owner, value="GET /api/accounts", claim_type="endpoint"):
    owner_column = "UserId" if model is UserClaim else "RoleId"
    return model(**{owner_column: owner}, ClaimType=claim_type, ClaimValue=value)


# ---------------------------------------------------------------------------
# Users and user types: every user belongs to exactly one user type
# ---------------------------------------------------------------------------

class TestUserTypes:
    async def test_every_user_has_exactly_one_user_type(self, persisted, bank):
        users = await persisted.all(select(User))

        assert {user.FirstName: user.UserTypeId for user in users} == {
            "Ada": AppConstants.CustomerUserTypeId, "Ben": AppConstants.CustomerUserTypeId,
            "Cy": AppConstants.CustomerUserTypeId, "Dee": AppConstants.StaffUserTypeId}

    async def test_user_without_a_user_type_is_refused(self, unit_of_work, persisted, bank):
        with pytest.raises(IntegrityError, match="NOT NULL"):
            await unit_of_work.users.add_single_async(User(LastName="Quinn", FirstName="Eve",
                                                           Email="example20@example.com", Password="hash"))

        assert await persisted.count(User) == len(bank.user_ids)

    async def test_user_of_a_missing_user_type_is_refused(self, unit_of_work, persisted, bank):
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.users.add_single_async(User(LastName="Quinn", FirstName="Eve", Password="hash",
                                                           Email="example20@example.com", UserTypeId=MISSING_ID))

        assert await persisted.count(User) == len(bank.user_ids)

    async def test_user_type_and_its_users_load_through_the_relationships(self, unit_of_work, bank):
        staff_type = await unit_of_work.user_types.get_by_id_async(bank.user_type_ids["Staff"], includes=["users"])
        ada = await unit_of_work.users.get_by_id_async(bank.user_ids["Ada"], includes=["user_type"])

        assert [user.FirstName for user in staff_type.users] == ["Dee"]
        assert (ada.user_type.Name, ada.user_type.Active) == ("Customer", True)

    @pytest.mark.parametrize("user_type", ["Customer", "Staff"])
    async def test_user_type_in_use_cannot_be_deleted(self, unit_of_work, persisted, bank, user_type):
        with pytest.raises(IntegrityError):
            await unit_of_work.user_types.delete_by_id_async(bank.user_type_ids[user_type])

        assert await persisted.get(UserType, bank.user_type_ids[user_type]) is not None

    @pytest.mark.parametrize("code, name, taken", [("PARTNER", "Staff", "UserTypes.Name"),
                                                    ("STAFF", "Partner", "UserTypes.Code")], ids=["name", "code"])
    async def test_user_type_name_and_code_are_unique(self, unit_of_work, persisted, code, name, taken):
        with pytest.raises(IntegrityError, match=f"UNIQUE constraint failed: {taken}"):
            await unit_of_work.user_types.add_single_async(UserType(Code=code, Name=name))

        assert await persisted.count(UserType) == 2

    async def test_user_type_without_a_code_is_refused(self, unit_of_work, persisted):
        with pytest.raises(IntegrityError, match="NOT NULL constraint failed: UserTypes.Code"):
            await unit_of_work.user_types.add_single_async(UserType(Name="Partner"))

        assert await persisted.count(UserType) == 2

    async def test_new_user_type_is_active(self, unit_of_work, persisted):
        user_type = await unit_of_work.user_types.add_single_async(UserType(Code="PARTNER", Name="Partner"))

        assert (await persisted.get(UserType, user_type.Id)).Active is True


# ---------------------------------------------------------------------------
# Roles and user types: every role belongs to exactly one user type
# ---------------------------------------------------------------------------

class TestRoles:
    async def test_every_role_belongs_to_exactly_one_user_type(self, persisted, bank):
        roles = await persisted.all(select(Role))

        assert {role.Name: role.UserTypeId for role in roles} == {
            "Customer": AppConstants.CustomerUserTypeId, "Staff": AppConstants.StaffUserTypeId,
            "Admin": AppConstants.StaffUserTypeId, "SuperAdmin": AppConstants.StaffUserTypeId}

    async def test_roles_of_a_user_type_load_through_the_relationships(self, unit_of_work, bank):
        staff_type = await unit_of_work.user_types.get_by_id_async(bank.user_type_ids["Staff"], includes=["roles"])
        admin = await unit_of_work.roles.get_by_id_async(bank.role_ids["Admin"], includes=["user_type"])

        assert sorted(role.Name for role in staff_type.roles) == ["Admin", "Staff", "SuperAdmin"]
        assert admin.user_type is staff_type

    @pytest.mark.parametrize("missing, message", [("UserTypeId", "NOT NULL"), ("Code", "NOT NULL")])
    async def test_role_without_a_user_type_or_a_code_is_refused(self, unit_of_work, persisted, missing, message):
        values = {"Code": "AUDITOR", "Name": "Auditor", "UserTypeId": AppConstants.StaffUserTypeId}
        del values[missing]

        with pytest.raises(IntegrityError, match=f"{message} constraint failed: Roles.{missing}"):
            await unit_of_work.roles.add_single_async(Role(**values))

        assert await persisted.count(Role) == 4

    async def test_role_of_a_missing_user_type_is_refused(self, unit_of_work, persisted):
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.roles.add_single_async(Role(Code="AUDITOR", Name="Auditor", UserTypeId=MISSING_ID))

        assert await persisted.count(Role) == 4

    @pytest.mark.parametrize("code, name, taken", [("AUDITOR", "Admin", "Roles.Name"),
                                                    ("ADMIN", "Auditor", "Roles.Code")], ids=["name", "code"])
    async def test_role_name_and_code_are_unique(self, unit_of_work, persisted, code, name, taken):
        with pytest.raises(IntegrityError, match=f"UNIQUE constraint failed: {taken}"):
            await unit_of_work.roles.add_single_async(Role(Code=code, Name=name,
                                                           UserTypeId=AppConstants.StaffUserTypeId))

        assert await persisted.count(Role) == 4

    async def test_new_role_is_active(self, unit_of_work, persisted, new_role):
        role = await unit_of_work.roles.add_single_async(new_role())

        assert (await persisted.get(Role, role.Id)).Active is True

    async def test_user_type_with_roles_cannot_be_deleted(self, unit_of_work, persisted):
        # A user type nobody belongs to yet, but with a role: Roles.UserTypeId is ON DELETE RESTRICT.
        user_type = await unit_of_work.user_types.add_single_async(UserType(Code="PARTNER", Name="Partner"))
        await unit_of_work.roles.add_single_async(Role(Code="PARTNER", Name="Partner", UserTypeId=user_type.Id))

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.user_types.delete_by_id_async(user_type.Id)

        assert await persisted.get(UserType, user_type.Id) is not None


# ---------------------------------------------------------------------------
# Users and roles (UserRoles): every user has exactly one role
# ---------------------------------------------------------------------------

class TestUserRoles:
    async def test_every_user_has_exactly_one_role(self, persisted, bank):
        roles_per_user = {}
        for name, user_id in bank.user_ids.items():
            roles_per_user[name] = await persisted.scalar(select(func.count()).select_from(UserRole)
                                                          .where(UserRole.UserId == user_id))
        user_roles = await persisted.all(select(UserRole))

        assert roles_per_user == {name: 1 for name in bank.user_ids}
        assert {user_role.UserId: user_role.RoleId for user_role in user_roles} == {
            bank.user_ids["Ada"]: AppConstants.CustomerRoleId, bank.user_ids["Ben"]: AppConstants.CustomerRoleId,
            bank.user_ids["Cy"]: AppConstants.CustomerRoleId, bank.user_ids["Dee"]: AppConstants.StaffRoleId}

    async def test_second_role_for_a_user_is_refused(self, unit_of_work, persisted, bank):
        with pytest.raises(IntegrityError, match="UNIQUE constraint failed: UserRoles.UserId"):
            await unit_of_work.user_roles.add_single_async(UserRole(UserId=bank.user_ids["Dee"],
                                                                    RoleId=AppConstants.AdminRoleId,
                                                                    UserTypeId=AppConstants.StaffUserTypeId))

        assert await persisted.count(UserRole, UserRole.UserId == bank.user_ids["Dee"]) == 1

    @pytest.mark.parametrize("missing", ["user", "role"])
    async def test_role_of_a_missing_user_or_a_missing_role_is_refused(self, unit_of_work, persisted, bank, missing):
        user = await unit_of_work.users.add_single_async(_new_user(bank))
        user_id = MISSING_USER_ID if missing == "user" else user.Id
        role_id = MISSING_ID if missing == "role" else AppConstants.CustomerRoleId

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.user_roles.add_single_async(UserRole(UserId=user_id, RoleId=role_id,
                                                                    UserTypeId=AppConstants.CustomerUserTypeId))

        assert await persisted.count(UserRole) == len(bank.user_ids)

    async def test_role_of_a_user_loads_through_the_relationships(self, unit_of_work, bank):
        dee = await unit_of_work.users.get_by_id_async(bank.user_ids["Dee"], includes=["user_role.role"])
        customer_role = await unit_of_work.roles.get_by_id_async(AppConstants.CustomerRoleId,
                                                                 includes=["user_roles.user"])

        assert (dee.user_role.Id, dee.user_role.role.Name, dee.user_role.Active) == \
               (bank.user_role_ids["Dee"], "Staff", True)
        assert dee.user_role.user is dee
        assert sorted(user_role.user.FirstName for user_role in customer_role.user_roles) == ["Ada", "Ben", "Cy"]

    async def test_role_in_use_cannot_be_deleted(self, unit_of_work, persisted):
        with pytest.raises(IntegrityError):
            await unit_of_work.roles.delete_by_id_async(AppConstants.StaffRoleId)

        assert await persisted.get(Role, AppConstants.StaffRoleId) is not None

    async def test_user_with_a_role_cannot_be_deleted_before_its_role(self, unit_of_work, persisted, bank):
        user = await unit_of_work.users.add_single_async(_new_user(bank))
        await unit_of_work.user_roles.add_single_async(UserRole(UserId=user.Id, RoleId=AppConstants.CustomerRoleId,
                                                                UserTypeId=AppConstants.CustomerUserTypeId))

        with pytest.raises(IntegrityError):
            await unit_of_work.users.delete_by_id_async(user.Id)
        assert await persisted.get(User, user.Id) is not None

        unit_of_work.user_roles.delete_range(UserRole.UserId == user.Id)
        unit_of_work.users.delete_by_id(user.Id)
        await unit_of_work.save_changes_async()
        assert await persisted.get(User, user.Id) is None

    async def test_user_and_its_role_are_saved_together(self, unit_of_work, persisted, bank):
        role = await unit_of_work.roles.get_by_id_async(AppConstants.AdminRoleId)
        user = unit_of_work.users.add_single(_new_user(bank, user_type="Staff"))
        unit_of_work.user_roles.add_single(UserRole(user=user, role=role, UserTypeId=AppConstants.StaffUserTypeId))

        await unit_of_work.save_changes_async()

        stored = await persisted.all(select(UserRole).where(UserRole.UserId == user.Id))
        assert [user_role.RoleId for user_role in stored] == [AppConstants.AdminRoleId]
        assert user.user_role.role is role

    async def test_every_role_of_a_user_is_of_the_users_user_type(self, persisted, bank):
        user_roles = await persisted.all(select(UserRole))
        users = {user.Id: user for user in await persisted.all(select(User))}
        roles = {role.Id: role for role in await persisted.all(select(Role))}

        for user_role in user_roles:
            assert user_role.UserTypeId == users[user_role.UserId].UserTypeId == roles[user_role.RoleId].UserTypeId

    @pytest.mark.parametrize("user_type, role, user_type_id", [
        ("Customer", AppConstants.AdminRoleId, AppConstants.CustomerUserTypeId),    # the role is not of that type
        ("Customer", AppConstants.AdminRoleId, AppConstants.StaffUserTypeId),       # the user is not of that type
        ("Staff", AppConstants.CustomerRoleId, AppConstants.StaffUserTypeId),
        ("Staff", AppConstants.CustomerRoleId, AppConstants.CustomerUserTypeId),
    ], ids=["customer-admin-as-customer", "customer-admin-as-staff", "staff-customer-as-staff",
            "staff-customer-as-customer"])
    async def test_database_refuses_a_role_of_another_user_type(self, unit_of_work, persisted, bank, user_type,
                                                                role, user_type_id):
        # The composite foreign keys to Users (Id, UserTypeId) and Roles (Id, UserTypeId) share UserTypeId: whatever
        # UserTypeId says, the user and the role cannot both match it.
        user = await unit_of_work.users.add_single_async(_new_user(bank, user_type=user_type))

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.user_roles.add_single_async(UserRole(UserId=user.Id, RoleId=role,
                                                                    UserTypeId=user_type_id))

        assert await persisted.count(UserRole, UserRole.UserId == user.Id) == 0

    async def test_database_refuses_changing_a_role_to_one_of_another_user_type(self, unit_of_work, persisted, bank):
        dee_role = await unit_of_work.user_roles.get_by_id_async(bank.user_role_ids["Dee"])

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.user_roles.update_single_async(dee_role, {"RoleId": AppConstants.CustomerRoleId})

        assert (await persisted.get(UserRole, bank.user_role_ids["Dee"])).RoleId == AppConstants.StaffRoleId

    async def test_role_user_type_cannot_change_while_users_have_the_role(self, unit_of_work, persisted):
        admin = await unit_of_work.roles.get_by_id_async(AppConstants.StaffRoleId)

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.roles.update_single_async(admin, {"UserTypeId": AppConstants.CustomerUserTypeId})

        assert (await persisted.get(Role, AppConstants.StaffRoleId)).UserTypeId == AppConstants.StaffUserTypeId


# ---------------------------------------------------------------------------
# Claims: user claims belong to users, role claims belong to roles
# ---------------------------------------------------------------------------

class TestUserClaims:
    async def test_claims_belong_to_their_user(self, unit_of_work, bank):
        await unit_of_work.user_claims.add_range_async([_claim(UserClaim, bank.user_ids["Dee"], "GET /api/staff"),
                                                        _claim(UserClaim, bank.user_ids["Dee"], "PUT /api/staff"),
                                                        _claim(UserClaim, bank.user_ids["Ada"], "GET /api/accounts")])

        dee = await unit_of_work.users.get_by_id_async(bank.user_ids["Dee"], includes=["claims"])

        assert sorted(claim.ClaimValue for claim in dee.claims) == ["GET /api/staff", "PUT /api/staff"]
        assert all(claim.user is dee and claim.Active for claim in dee.claims)

    async def test_claim_of_a_missing_user_is_refused(self, unit_of_work, persisted):
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.user_claims.add_single_async(_claim(UserClaim, MISSING_USER_ID))

        assert await persisted.count(UserClaim) == 0

    async def test_same_claim_is_given_to_a_user_once(self, unit_of_work, persisted, bank):
        await unit_of_work.user_claims.add_single_async(_claim(UserClaim, bank.user_ids["Dee"]))

        with pytest.raises(IntegrityError, match="UNIQUE"):
            await unit_of_work.user_claims.add_single_async(_claim(UserClaim, bank.user_ids["Dee"]))

        assert await persisted.count(UserClaim) == 1

    async def test_same_claim_can_be_given_to_several_users_and_with_another_type(self, unit_of_work, persisted, bank):
        await unit_of_work.user_claims.add_range_async([
            _claim(UserClaim, bank.user_ids["Dee"]), _claim(UserClaim, bank.user_ids["Ada"]),
            _claim(UserClaim, bank.user_ids["Dee"], claim_type="permission")])

        assert await persisted.count(UserClaim) == 3

    async def test_user_with_claims_cannot_be_deleted_before_its_claims(self, unit_of_work, persisted, bank):
        user = await unit_of_work.users.add_single_async(_new_user(bank))
        await unit_of_work.user_claims.add_single_async(_claim(UserClaim, user.Id))

        with pytest.raises(IntegrityError):
            await unit_of_work.users.delete_by_id_async(user.Id)

        assert await persisted.get(User, user.Id) is not None
        assert await persisted.count(UserClaim, UserClaim.UserId == user.Id) == 1


class TestRoleClaims:
    async def test_claims_belong_to_their_role(self, unit_of_work):
        await unit_of_work.role_claims.add_range_async([
            _claim(RoleClaim, AppConstants.AdminRoleId, "DELETE /api/users"),
            _claim(RoleClaim, AppConstants.AdminRoleId, "GET /api/users"),
            _claim(RoleClaim, AppConstants.CustomerRoleId, "GET /api/accounts")])

        admin = await unit_of_work.roles.get_by_id_async(AppConstants.AdminRoleId, includes=["claims"])

        assert sorted(claim.ClaimValue for claim in admin.claims) == ["DELETE /api/users", "GET /api/users"]
        assert all(claim.role is admin and claim.Active for claim in admin.claims)

    async def test_users_get_the_claims_of_their_role_through_it(self, unit_of_work, bank):
        await unit_of_work.role_claims.add_single_async(_claim(RoleClaim, AppConstants.CustomerRoleId))

        users = await unit_of_work.users.get_range_async(includes=["user_role.role.claims"], order_by=[User.FirstName])

        assert {user.FirstName: [claim.ClaimValue for claim in user.user_role.role.claims] for user in users} == \
               {"Ada": ["GET /api/accounts"], "Ben": ["GET /api/accounts"], "Cy": ["GET /api/accounts"], "Dee": []}

    async def test_claim_of_a_missing_role_is_refused(self, unit_of_work, persisted):
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.role_claims.add_single_async(_claim(RoleClaim, MISSING_ID))

        assert await persisted.count(RoleClaim) == 0

    async def test_same_claim_is_given_to_a_role_once(self, unit_of_work, persisted):
        await unit_of_work.role_claims.add_single_async(_claim(RoleClaim, AppConstants.AdminRoleId))

        with pytest.raises(IntegrityError, match="UNIQUE"):
            await unit_of_work.role_claims.add_single_async(_claim(RoleClaim, AppConstants.AdminRoleId))

        assert await persisted.count(RoleClaim) == 1

    async def test_role_with_claims_cannot_be_deleted_before_its_claims(self, unit_of_work, persisted):
        await unit_of_work.role_claims.add_single_async(_claim(RoleClaim, AppConstants.SuperAdminRoleId))

        with pytest.raises(IntegrityError):
            await unit_of_work.roles.delete_by_id_async(AppConstants.SuperAdminRoleId)
        assert await persisted.get(Role, AppConstants.SuperAdminRoleId) is not None

        unit_of_work.role_claims.delete_range(RoleClaim.RoleId == AppConstants.SuperAdminRoleId)
        unit_of_work.roles.delete_by_id(AppConstants.SuperAdminRoleId)
        await unit_of_work.save_changes_async()
        assert await persisted.get(Role, AppConstants.SuperAdminRoleId) is None


# ---------------------------------------------------------------------------
# Staff and customer records belong to a user of their user type
# ---------------------------------------------------------------------------

class TestStaffAndCustomerUserTypes:
    @pytest.mark.parametrize("model, values, user_type", [
        (Staff, {"Position": "Teller"}, "Staff"),
        (Customer, {"Address": "Eve Street"}, "Customer"),
    ], ids=["staff", "customer"])
    async def test_record_gets_the_user_type_of_its_table(self, unit_of_work, bank, model, values, user_type):
        user = await unit_of_work.users.add_single_async(_new_user(bank, user_type=user_type))

        record = await unit_of_work.get_repository(model).add_single_async(model(UserId=user.Id, **values))

        assert record.UserTypeId == bank.user_type_ids[user_type]

    @pytest.mark.parametrize("model, values, user_type", [
        (Staff, {"Position": "Teller"}, "Customer"),
        (Customer, {"Address": "Eve Street"}, "Staff"),
    ], ids=["staff-record-for-a-customer", "customer-record-for-a-staff-member"])
    async def test_record_for_a_user_of_the_other_user_type_is_refused(self, unit_of_work, persisted, bank, model,
                                                                       values, user_type):
        user = await unit_of_work.users.add_single_async(_new_user(bank, user_type=user_type))

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.get_repository(model).add_single_async(model(UserId=user.Id, **values))

        assert await persisted.count(model, model.UserId == user.Id) == 0

    @pytest.mark.parametrize("model, values, other_user_type", [
        (Staff, {"Position": "Teller"}, AppConstants.CustomerUserTypeId),
        (Customer, {"Address": "Eve Street"}, AppConstants.StaffUserTypeId),
    ], ids=["staff", "customer"])
    async def test_record_cannot_claim_the_other_user_type(self, unit_of_work, persisted, bank, model, values,
                                                           other_user_type):
        # Even with a user of that other user type, the record's own user type is fixed (check constraint).
        user_type = "Customer" if other_user_type == AppConstants.CustomerUserTypeId else "Staff"
        user = await unit_of_work.users.add_single_async(_new_user(bank, user_type=user_type))

        with pytest.raises(IntegrityError, match="CHECK constraint failed"):
            await unit_of_work.get_repository(model).add_single_async(
                model(UserId=user.Id, UserTypeId=other_user_type, **values))

        assert await persisted.count(model, model.UserId == user.Id) == 0

    @pytest.mark.parametrize("name, other_user_type", [("Dee", "Customer"), ("Ada", "Staff")],
                             ids=["staff-member", "customer"])
    async def test_user_type_of_a_user_with_a_record_cannot_change(self, unit_of_work, persisted, bank, name,
                                                                   other_user_type):
        user = await unit_of_work.users.get_by_id_async(bank.user_ids[name])

        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            await unit_of_work.users.update_single_async(user, {"UserTypeId": bank.user_type_ids[other_user_type]})

        assert (await persisted.get(User, bank.user_ids[name])).UserTypeId != bank.user_type_ids[other_user_type]

    async def test_user_cannot_be_both_a_staff_member_and_a_customer(self, unit_of_work, persisted, bank):
        with pytest.raises(IntegrityError):
            await unit_of_work.customers.add_single_async(Customer(UserId=bank.user_ids["Dee"], Address="Dee Street"))
        with pytest.raises(IntegrityError):
            await unit_of_work.staff.add_single_async(Staff(UserId=bank.user_ids["Ada"], Position="Teller"))

        assert await persisted.count(Customer, Customer.UserId == bank.user_ids["Dee"]) == 0
        assert await persisted.count(Staff, Staff.UserId == bank.user_ids["Ada"]) == 0
