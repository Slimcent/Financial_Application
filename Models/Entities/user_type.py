from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Integer, String, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity

if TYPE_CHECKING:
    from Models.Entities.user import User


class UserType(BaseEntity):
    """The kind of user someone is in the system, e.g. a customer or a staff member (see AppConstants). Every user
    has exactly one user type."""

    __tablename__ = "UserTypes"

    Id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    Name: Mapped[str] = mapped_column(String(50), unique=True)
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    # A user type in use cannot be deleted (Users.UserTypeId is ON DELETE RESTRICT).
    users: Mapped[list["User"]] = relationship(back_populates="user_type", lazy=LAZY, passive_deletes="all")
