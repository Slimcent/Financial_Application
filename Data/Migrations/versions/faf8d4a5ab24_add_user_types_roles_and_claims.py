"""add user types, user roles and claims

Adds the tables for authentication and authorisation and moves the role of a user from Users.RoleId to UserRoles:

* UserTypes (lookup): the kind of user - Customer (1) or Staff (2), the identifiers of AppConstants. Both rows are
  inserted here, because existing users are given a user type; the application's lookup seeding finds them.
* Users.UserTypeId (required): every user belongs to one user type. Existing users get the type of their staff or
  customer record; users with neither get Staff if their role is a staff role (Staff, Admin, SuperAdmin), Customer
  otherwise.
* UserRoles: one role per user. Existing users keep their role: Users.RoleId is copied to UserRoles, then dropped.
* Staff.UserTypeId / Customers.UserTypeId: always Staff / Customer (check constraints); with UserId, foreign keys
  to Users (Id, UserTypeId), so a staff record belongs to a user of the staff user type and a customer record to a
  user of the customer user type. A user that has both a staff and a customer record cannot be migrated: the upgrade
  stops before changing anything (see _refuse_users_with_both_records).
* UserClaims and RoleClaims: claims (e.g. endpoints) given to a user in addition to the claims of the user's role,
  and the claims of a role.

Every new table has an Active column (existing rows: active) and the UpdatedAt trigger of the other tables.

Revision ID: faf8d4a5ab24
Revises: 87878a138824
Create Date: 2026-11-28 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


# revision identifiers, used by Alembic.
revision: str = 'faf8d4a5ab24'
down_revision: Union[str, None] = '87878a138824'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# AppConstants.CustomerUserTypeId / StaffUserTypeId, CustomerRoleId / StaffRoleId and the roles of the staff user type
# (AppConstants.UserTypeRoleIds) when this revision was written.
CUSTOMER_USER_TYPE_ID = 1
STAFF_USER_TYPE_ID = 2
CUSTOMER_ROLE_ID = 1
STAFF_ROLE_ID = 2
STAFF_ROLE_IDS = (2, 3, 4)  # Staff, Admin, SuperAdmin


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column('CreatedAt', mysql.DATETIME(fsp=6), server_default=sa.text('(UTC_TIMESTAMP(6))'), nullable=False),
        sa.Column('UpdatedAt', mysql.DATETIME(fsp=6), server_default=sa.text('(UTC_TIMESTAMP(6))'), nullable=False),
        sa.Column('CreatedBy', sa.Uuid(native_uuid=False), nullable=True),
        sa.Column('UpdatedBy', sa.Uuid(native_uuid=False), nullable=True),
    ]


def _create_updated_at_trigger(table_name: str) -> None:
    op.execute(
        f"CREATE TRIGGER `trg_{table_name}_UpdatedAt` BEFORE UPDATE ON `{table_name}` FOR EACH ROW SET NEW.`UpdatedAt` = "
        "IF(NEW.`UpdatedAt` <=> OLD.`UpdatedAt`, UTC_TIMESTAMP(6), NEW.`UpdatedAt`)"
    )


def _refuse_users_with_both_records() -> None:
    """A user belongs to one user type, so a user with both a staff and a customer record cannot be migrated. Checked
    before anything is changed (MySQL commits each schema change at once). Only possible against a database: when
    the SQL is generated offline, run the query below yourself first."""
    if op.get_context().as_sql:
        return
    count = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM `Staff` INNER JOIN `Customers` ON `Customers`.`UserId` = `Staff`.`UserId`")).scalar()
    if count:
        raise RuntimeError(f"{count} user(s) have both a staff and a customer record; a user can only be of one user "
                           "type. Remove one of the two records of each such user, then run the upgrade again.")


def upgrade() -> None:
    """Upgrade schema."""
    _refuse_users_with_both_records()

    # ### UserTypes ###
    op.create_table('UserTypes',
    sa.Column('Id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('Name', sa.String(length=50), nullable=False),
    sa.Column('Active', sa.Boolean(), server_default=sa.true(), nullable=False),
    *_audit_columns(),
    sa.PrimaryKeyConstraint('Id', name=op.f('pk_UserTypes')),
    sa.UniqueConstraint('Name', name=op.f('uq_UserTypes_Name'))
    )
    _create_updated_at_trigger('UserTypes')
    op.execute(f"INSERT INTO `UserTypes` (`Id`, `Name`) "
               f"VALUES ({CUSTOMER_USER_TYPE_ID}, 'Customer'), ({STAFF_USER_TYPE_ID}, 'Staff')")

    # ### Users.UserTypeId: added, filled in for the existing users, then required ###
    op.add_column('Users', sa.Column('UserTypeId', sa.Integer(), nullable=True))
    op.execute(
        f"UPDATE `Users` SET `UserTypeId` = CASE "
        f"WHEN EXISTS (SELECT 1 FROM `Staff` WHERE `Staff`.`UserId` = `Users`.`Id`) THEN {STAFF_USER_TYPE_ID} "
        f"WHEN EXISTS (SELECT 1 FROM `Customers` WHERE `Customers`.`UserId` = `Users`.`Id`) THEN {CUSTOMER_USER_TYPE_ID} "
        f"WHEN `RoleId` IN ({', '.join(map(str, STAFF_ROLE_IDS))}) THEN {STAFF_USER_TYPE_ID} "
        f"ELSE {CUSTOMER_USER_TYPE_ID} END"
    )
    op.alter_column('Users', 'UserTypeId', existing_type=sa.Integer(), nullable=False)
    op.create_index(op.f('ix_Users_UserTypeId'), 'Users', ['UserTypeId'], unique=False)
    op.create_unique_constraint(op.f('uq_Users_Id_UserTypeId'), 'Users', ['Id', 'UserTypeId'])
    op.create_foreign_key(op.f('fk_Users_UserTypeId_UserTypes'), 'Users', 'UserTypes', ['UserTypeId'], ['Id'],
                          ondelete='RESTRICT')

    # ### UserRoles: the role of every existing user, then Users.RoleId is dropped ###
    op.create_table('UserRoles',
    sa.Column('Id', sa.Uuid(native_uuid=False), nullable=False),
    sa.Column('UserId', sa.Uuid(native_uuid=False), nullable=False),
    sa.Column('RoleId', sa.Integer(), nullable=False),
    sa.Column('Active', sa.Boolean(), server_default=sa.true(), nullable=False),
    *_audit_columns(),
    sa.ForeignKeyConstraint(['RoleId'], ['Roles.Id'], name=op.f('fk_UserRoles_RoleId_Roles'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['UserId'], ['Users.Id'], name=op.f('fk_UserRoles_UserId_Users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('Id', name=op.f('pk_UserRoles')),
    sa.UniqueConstraint('UserId', name=op.f('uq_UserRoles_UserId'))
    )
    op.create_index(op.f('ix_UserRoles_RoleId'), 'UserRoles', ['RoleId'], unique=False)
    _create_updated_at_trigger('UserRoles')
    # GUID keys are stored as 32 lowercase hex digits (CHAR(32)), as the entities store them.
    op.execute("INSERT INTO `UserRoles` (`Id`, `UserId`, `RoleId`) "
               "SELECT REPLACE(UUID(), '-', ''), `Id`, `RoleId` FROM `Users`")
    op.drop_constraint(op.f('fk_Users_RoleId_Roles'), 'Users', type_='foreignkey')
    op.drop_index(op.f('ix_Users_RoleId'), table_name='Users')
    op.drop_column('Users', 'RoleId')

    # ### Staff / Customers: their user is of the staff / customer user type ###
    for table_name, user_type_id, check_name in (('Staff', STAFF_USER_TYPE_ID, 'user_type_staff'),
                                                 ('Customers', CUSTOMER_USER_TYPE_ID, 'user_type_customer')):
        op.add_column(table_name, sa.Column('UserTypeId', sa.Integer(), server_default=str(user_type_id),
                                            nullable=False))
        op.create_check_constraint(op.f(f'ck_{table_name}_{check_name}'), table_name,
                                   f'UserTypeId = {user_type_id}')
        op.create_index(op.f(f'ix_{table_name}_UserId_UserTypeId'), table_name, ['UserId', 'UserTypeId'],
                        unique=False)
        op.create_foreign_key(op.f(f'fk_{table_name}_UserId_UserTypeId_Users'), table_name, 'Users',
                              ['UserId', 'UserTypeId'], ['Id', 'UserTypeId'], ondelete='RESTRICT')

    # ### UserClaims / RoleClaims ###
    op.create_table('UserClaims',
    sa.Column('Id', sa.Uuid(native_uuid=False), nullable=False),
    sa.Column('UserId', sa.Uuid(native_uuid=False), nullable=False),
    sa.Column('ClaimType', sa.String(length=100), nullable=False),
    sa.Column('ClaimValue', sa.String(length=255), nullable=False),
    sa.Column('Active', sa.Boolean(), server_default=sa.true(), nullable=False),
    *_audit_columns(),
    sa.ForeignKeyConstraint(['UserId'], ['Users.Id'], name=op.f('fk_UserClaims_UserId_Users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('Id', name=op.f('pk_UserClaims')),
    sa.UniqueConstraint('UserId', 'ClaimType', 'ClaimValue', name=op.f('uq_UserClaims_UserId_ClaimType_ClaimValue'))
    )
    _create_updated_at_trigger('UserClaims')
    op.create_table('RoleClaims',
    sa.Column('Id', sa.Uuid(native_uuid=False), nullable=False),
    sa.Column('RoleId', sa.Integer(), nullable=False),
    sa.Column('ClaimType', sa.String(length=100), nullable=False),
    sa.Column('ClaimValue', sa.String(length=255), nullable=False),
    sa.Column('Active', sa.Boolean(), server_default=sa.true(), nullable=False),
    *_audit_columns(),
    sa.ForeignKeyConstraint(['RoleId'], ['Roles.Id'], name=op.f('fk_RoleClaims_RoleId_Roles'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('Id', name=op.f('pk_RoleClaims')),
    sa.UniqueConstraint('RoleId', 'ClaimType', 'ClaimValue', name=op.f('uq_RoleClaims_RoleId_ClaimType_ClaimValue'))
    )
    _create_updated_at_trigger('RoleClaims')


def downgrade() -> None:
    """Downgrade schema."""
    # UpdatedAt triggers are dropped with their tables.
    op.drop_table('RoleClaims')
    op.drop_table('UserClaims')

    # ### Staff / Customers ###
    for table_name, check_name in (('Customers', 'user_type_customer'), ('Staff', 'user_type_staff')):
        op.drop_constraint(op.f(f'fk_{table_name}_UserId_UserTypeId_Users'), table_name, type_='foreignkey')
        op.drop_index(op.f(f'ix_{table_name}_UserId_UserTypeId'), table_name=table_name)
        op.drop_constraint(op.f(f'ck_{table_name}_{check_name}'), table_name, type_='check')
        op.drop_column(table_name, 'UserTypeId')

    # ### Users.RoleId: back from UserRoles (users without a role get the role of their user type) ###
    op.add_column('Users', sa.Column('RoleId', sa.Integer(), nullable=True))
    op.execute(
        f"UPDATE `Users` SET `RoleId` = COALESCE("
        f"(SELECT `UserRoles`.`RoleId` FROM `UserRoles` WHERE `UserRoles`.`UserId` = `Users`.`Id`), "
        f"CASE WHEN `UserTypeId` = {STAFF_USER_TYPE_ID} THEN {STAFF_ROLE_ID} ELSE {CUSTOMER_ROLE_ID} END)"
    )
    op.alter_column('Users', 'RoleId', existing_type=sa.Integer(), nullable=False)
    op.create_index(op.f('ix_Users_RoleId'), 'Users', ['RoleId'], unique=False)
    op.create_foreign_key(op.f('fk_Users_RoleId_Roles'), 'Users', 'Roles', ['RoleId'], ['Id'], ondelete='RESTRICT')
    op.drop_table('UserRoles')

    # ### Users.UserTypeId and UserTypes ###
    op.drop_constraint(op.f('fk_Users_UserTypeId_UserTypes'), 'Users', type_='foreignkey')
    op.drop_constraint(op.f('uq_Users_Id_UserTypeId'), 'Users', type_='unique')
    op.drop_index(op.f('ix_Users_UserTypeId'), table_name='Users')
    op.drop_column('Users', 'UserTypeId')
    op.drop_table('UserTypes')
