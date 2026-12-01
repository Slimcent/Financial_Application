import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.Roles import Role
    from Models.Entities.user import User


class UserRole(BaseEntity):
    """The role of a user: one role per user."""

    __tablename__ = "UserRoles"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    UserId: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("Users.Id", ondelete="RESTRICT"),
                                              unique=True)  # one role per user
    RoleId: Mapped[int] = mapped_column(Integer, ForeignKey("Roles.Id", ondelete="RESTRICT"), index=True)
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    user: Mapped["User"] = relationship(back_populates="user_role", lazy=LAZY)
    role: Mapped["Role"] = relationship(back_populates="user_roles", lazy=LAZY)
