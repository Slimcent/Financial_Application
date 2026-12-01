from typing import TYPE_CHECKING

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity

if TYPE_CHECKING:
    from Models.Entities.role_claim import RoleClaim
    from Models.Entities.user_role import UserRole


class Role(BaseEntity):
    __tablename__ = "Roles"

    Id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    Name: Mapped[str] = mapped_column(String(100), unique=True)

    # A role in use cannot be deleted (UserRoles.RoleId and RoleClaims.RoleId are ON DELETE RESTRICT).
    user_roles: Mapped[list["UserRole"]] = relationship(back_populates="role", lazy=LAZY, passive_deletes="all")
    claims: Mapped[list["RoleClaim"]] = relationship(back_populates="role", lazy=LAZY, passive_deletes="all")
