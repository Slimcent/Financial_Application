"""enforce the user type of a user's role in the database

A user can only have a role of its own user type. The user service checked it; the database now enforces it too, with
the technique Staff and Customers use:

* UserRoles.UserTypeId (required): the user type of both the user and the role, filled in from the user.
* Foreign keys UserRoles (UserId, UserTypeId) -> Users (Id, UserTypeId) and UserRoles (RoleId, UserTypeId) ->
  Roles (Id, UserTypeId), with the unique key Roles (Id, UserTypeId) they need: a UserRoles row whose user and role
  are of different user types cannot be stored.
* The index of UserRoles.RoleId is replaced by an index on (RoleId, UserTypeId), which serves both foreign keys.

If a user already has a role of another user type, the upgrade stops before changing anything (see
_refuse_users_with_a_role_of_another_user_type).

Revision ID: 8d2f6b1c4e90
Revises: 3c9e1a7d5b42
Create Date: 2026-12-07 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8d2f6b1c4e90'
down_revision: Union[str, None] = '3c9e1a7d5b42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _refuse_users_with_a_role_of_another_user_type() -> None:
    """A UserRoles row whose user and role are of different user types cannot get the foreign keys. Checked before
    anything is changed (MySQL commits each schema change at once). Only possible against a database: when the SQL is
    generated offline, run the query below yourself first."""
    if op.get_context().as_sql:
        return
    count = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM `UserRoles` "
        "INNER JOIN `Users` ON `Users`.`Id` = `UserRoles`.`UserId` "
        "INNER JOIN `Roles` ON `Roles`.`Id` = `UserRoles`.`RoleId` "
        "WHERE `Users`.`UserTypeId` <> `Roles`.`UserTypeId`")).scalar()
    if count:
        raise RuntimeError(f"{count} user(s) have a role that does not belong to their user type; a user can only have "
                           "a role of its own user type. Give each such user a role of its user type, then run the "
                           "upgrade again.")


def upgrade() -> None:
    """Upgrade schema."""
    _refuse_users_with_a_role_of_another_user_type()

    # ### UserRoles.UserTypeId: added, filled in from the users, then required ###
    op.add_column('UserRoles', sa.Column('UserTypeId', sa.Integer(), nullable=True))
    op.execute("UPDATE `UserRoles` SET `UserTypeId` = "
               "(SELECT `Users`.`UserTypeId` FROM `Users` WHERE `Users`.`Id` = `UserRoles`.`UserId`)")
    op.alter_column('UserRoles', 'UserTypeId', existing_type=sa.Integer(), nullable=False)

    # ### The keys the composite foreign keys refer to and use ###
    op.create_unique_constraint(op.f('uq_Roles_Id_UserTypeId'), 'Roles', ['Id', 'UserTypeId'])
    op.create_index(op.f('ix_UserRoles_UserId_UserTypeId'), 'UserRoles', ['UserId', 'UserTypeId'], unique=False)
    op.create_index(op.f('ix_UserRoles_RoleId_UserTypeId'), 'UserRoles', ['RoleId', 'UserTypeId'], unique=False)

    # ### The user's role belongs to the user's user type ###
    op.create_foreign_key(op.f('fk_UserRoles_UserId_UserTypeId_Users'), 'UserRoles', 'Users',
                          ['UserId', 'UserTypeId'], ['Id', 'UserTypeId'], ondelete='RESTRICT')
    op.create_foreign_key(op.f('fk_UserRoles_RoleId_UserTypeId_Roles'), 'UserRoles', 'Roles',
                          ['RoleId', 'UserTypeId'], ['Id', 'UserTypeId'], ondelete='RESTRICT')

    # The (RoleId, UserTypeId) index now serves the RoleId foreign key (it exists before this one is dropped).
    op.drop_index(op.f('ix_UserRoles_RoleId'), table_name='UserRoles')


def downgrade() -> None:
    """Downgrade schema."""
    # The RoleId foreign key gets its own index back before the (RoleId, UserTypeId) index is dropped.
    op.create_index(op.f('ix_UserRoles_RoleId'), 'UserRoles', ['RoleId'], unique=False)

    op.drop_constraint(op.f('fk_UserRoles_RoleId_UserTypeId_Roles'), 'UserRoles', type_='foreignkey')
    op.drop_constraint(op.f('fk_UserRoles_UserId_UserTypeId_Users'), 'UserRoles', type_='foreignkey')
    op.drop_index(op.f('ix_UserRoles_RoleId_UserTypeId'), table_name='UserRoles')
    op.drop_index(op.f('ix_UserRoles_UserId_UserTypeId'), table_name='UserRoles')
    op.drop_constraint(op.f('uq_Roles_Id_UserTypeId'), 'Roles', type_='unique')

    op.drop_column('UserRoles', 'UserTypeId')
