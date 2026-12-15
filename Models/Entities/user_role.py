import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Index, Integer, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.role import Role
    from Models.Entities.user import User


class UserRole(BaseEntity):
    """The role of a user: one role per user, and a role of the user's own user type."""

    __tablename__ = "UserRoles"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    UserId: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("Users.Id", ondelete="RESTRICT"),
                                              unique=True)  # one role per user
    RoleId: Mapped[int] = mapped_column(Integer, ForeignKey("Roles.Id", ondelete="RESTRICT"))
    # The user type of both the user and the role; with UserId and RoleId, foreign keys to Users (Id, UserTypeId) and
    # Roles (Id, UserTypeId): see __table_args__. The database therefore refuses a role of another user type.
    UserTypeId: Mapped[int] = mapped_column(Integer)
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    # Joined on UserId / RoleId only (UserRoles also has the composite foreign keys).
    user: Mapped["User"] = relationship(back_populates="user_role", lazy=LAZY,
                                        primaryjoin="UserRole.UserId == User.Id", foreign_keys=[UserId])
    role: Mapped["Role"] = relationship(back_populates="user_roles", lazy=LAZY,
                                        primaryjoin="UserRole.RoleId == Role.Id", foreign_keys=[RoleId])

    __table_args__ = (
        # The user is of the user type of the role ...
        ForeignKeyConstraint(["UserId", "UserTypeId"], ["Users.Id", "Users.UserTypeId"], ondelete="RESTRICT"),
        # ... and the role belongs to that user type.
        ForeignKeyConstraint(["RoleId", "UserTypeId"], ["Roles.Id", "Roles.UserTypeId"], ondelete="RESTRICT"),
        Index(None, "UserId", "UserTypeId"),
        # also serves as the index for the RoleId foreign key
        Index(None, "RoleId", "UserTypeId"),
    )
