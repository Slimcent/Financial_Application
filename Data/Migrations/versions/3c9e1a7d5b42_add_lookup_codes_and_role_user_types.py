"""add lookup codes, role user types and active roles

* Code (required, unique) on every seeded lookup table - UserTypes, Roles, AccountTypes, TransactionTypes,
  TransactionModes, TransactionStatuses: a stable identifier, set when a row is created and never changed. The seeding
  recognises its rows by their identifier and code instead of their name, so a seeded row can be renamed. Existing rows
  get the code of the seed for their identifier (AppConstants); any other row gets '<TABLE PREFIX>_<Id>', e.g.
  'ACCOUNT_TYPE_5'.
* Roles.UserTypeId (required): the user type whose users can have the role, which used to be fixed in the code
  (AppConstants.UserTypeRoleIds). The customer role belongs to the customer user type, the staff, admin and super admin
  roles to the staff user type; any other role to the user type of the users who have it (customer if nobody has it).
  If a user has a role that would belong to another user type, the upgrade stops before changing anything (see
  _refuse_users_with_a_role_of_another_user_type).
* Roles.Active (existing roles: active).

Revision ID: 3c9e1a7d5b42
Revises: faf8d4a5ab24
Create Date: 2026-12-06 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3c9e1a7d5b42'
down_revision: Union[str, None] = 'faf8d4a5ab24'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The identifiers (AppConstants) and codes (Data/Seed/lookup_seed.py) of the seeded rows when this revision was written:
# {table: (prefix of the code of any other row, {Id: Code})}.
LOOKUP_CODES = {
    'UserTypes': ('USER_TYPE', {1: 'CUSTOMER', 2: 'STAFF'}),
    'Roles': ('ROLE', {1: 'CUSTOMER', 2: 'STAFF', 3: 'ADMIN', 4: 'SUPER_ADMIN'}),
    'AccountTypes': ('ACCOUNT_TYPE', {1: 'SAVINGS', 2: 'CURRENT'}),
    'TransactionTypes': ('TRANSACTION_TYPE', {1: 'DEPOSIT', 2: 'TRANSFER', 3: 'WITHDRAWAL'}),
    'TransactionModes': ('TRANSACTION_MODE', {1: 'CREDIT', 2: 'DEBIT'}),
    'TransactionStatuses': ('TRANSACTION_STATUS', {1: 'PENDING', 2: 'COMPLETED', 3: 'FAILED'}),
}
CODE_LENGTH = 50

# The user types and the roles that belonged to each (AppConstants.UserTypeRoleIds) when this revision was written.
CUSTOMER_USER_TYPE_ID = 1
STAFF_USER_TYPE_ID = 2
CUSTOMER_ROLE_IDS = (1,)         # Customer
STAFF_ROLE_IDS = (2, 3, 4)       # Staff, Admin, SuperAdmin


def _role_user_type_sql(role_id: str) -> str:
    """SQL: the user type of the role with the identifier ``role_id`` (an SQL expression)."""
    return (
        f"CASE WHEN {role_id} IN ({', '.join(map(str, CUSTOMER_ROLE_IDS))}) THEN {CUSTOMER_USER_TYPE_ID} "
        f"WHEN {role_id} IN ({', '.join(map(str, STAFF_ROLE_IDS))}) THEN {STAFF_USER_TYPE_ID} "
        f"ELSE COALESCE((SELECT MIN(`holder`.`UserTypeId`) FROM `UserRoles` AS `held` "
        f"INNER JOIN `Users` AS `holder` ON `holder`.`Id` = `held`.`UserId` WHERE `held`.`RoleId` = {role_id}), "
        f"{CUSTOMER_USER_TYPE_ID}) END"
    )


def _refuse_users_with_a_role_of_another_user_type() -> None:
    """A user can only have a role of its own user type, so a user whose role would belong to another user type (e.g. a
    customer with the admin role, or one of two users of different user types with the same other role) cannot be
    migrated. Checked before anything is changed (MySQL commits each schema change at once). Only possible against a
    database: when the SQL is generated offline, run the query below yourself first."""
    if op.get_context().as_sql:
        return
    count = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM `UserRoles` INNER JOIN `Users` ON `Users`.`Id` = `UserRoles`.`UserId` "
        f"WHERE `Users`.`UserTypeId` <> ({_role_user_type_sql('`UserRoles`.`RoleId`')})")).scalar()
    if count:
        raise RuntimeError(f"{count} user(s) have a role that does not belong to their user type; a user can only have "
                           "a role of its own user type. Give each such user a role of its user type, then run the "
                           "upgrade again.")


def upgrade() -> None:
    """Upgrade schema."""
    _refuse_users_with_a_role_of_another_user_type()

    # ### Code: added, filled in for the existing rows, then required and unique ###
    for table_name, (prefix, codes) in LOOKUP_CODES.items():
        op.add_column(table_name, sa.Column('Code', sa.String(length=CODE_LENGTH), nullable=True))
        seeded = " ".join(f"WHEN {row_id} THEN '{code}'" for row_id, code in sorted(codes.items()))
        op.execute(f"UPDATE `{table_name}` SET `Code` = CASE `Id` {seeded} ELSE CONCAT('{prefix}_', `Id`) END")
        op.alter_column(table_name, 'Code', existing_type=sa.String(length=CODE_LENGTH), nullable=False)
        op.create_unique_constraint(op.f(f'uq_{table_name}_Code'), table_name, ['Code'])

    # ### Roles.UserTypeId: added, filled in for the existing roles, then required ###
    op.add_column('Roles', sa.Column('UserTypeId', sa.Integer(), nullable=True))
    op.execute(f"UPDATE `Roles` SET `UserTypeId` = {_role_user_type_sql('`Roles`.`Id`')}")
    op.alter_column('Roles', 'UserTypeId', existing_type=sa.Integer(), nullable=False)
    op.create_index(op.f('ix_Roles_UserTypeId'), 'Roles', ['UserTypeId'], unique=False)
    op.create_foreign_key(op.f('fk_Roles_UserTypeId_UserTypes'), 'Roles', 'UserTypes', ['UserTypeId'], ['Id'],
                          ondelete='RESTRICT')

    # ### Roles.Active (existing roles stay active) ###
    op.add_column('Roles', sa.Column('Active', sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('Roles', 'Active')

    op.drop_constraint(op.f('fk_Roles_UserTypeId_UserTypes'), 'Roles', type_='foreignkey')
    op.drop_index(op.f('ix_Roles_UserTypeId'), table_name='Roles')
    op.drop_column('Roles', 'UserTypeId')

    for table_name in reversed(LOOKUP_CODES):
        op.drop_constraint(op.f(f'uq_{table_name}_Code'), table_name, type_='unique')
        op.drop_column(table_name, 'Code')
