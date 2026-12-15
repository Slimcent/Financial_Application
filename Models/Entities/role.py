from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity

if TYPE_CHECKING:
    from Models.Entities.role_claim import RoleClaim
    from Models.Entities.user_role import UserRole
    from Models.Entities.user_type import UserType


class Role(BaseEntity):
    """What a user may do. Every role belongs to one user type: only users of that user type can have it (e.g. the
    customer role belongs to the customer user type; the staff, admin and super admin roles to the staff user type)."""

    __tablename__ = "Roles"

    Id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # A stable identifier, set when the role is created and never changed (the seeding recognises its rows by it);
    # the name can be changed.
    Code: Mapped[str] = mapped_column(String(50), unique=True)
    Name: Mapped[str] = mapped_column(String(100), unique=True)
    # The user type whose users can have this role.
    UserTypeId: Mapped[int] = mapped_column(Integer, ForeignKey("UserTypes.Id", ondelete="RESTRICT"), index=True)
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    user_type: Mapped["UserType"] = relationship(back_populates="roles", lazy=LAZY)
    # A role in use cannot be deleted (UserRoles.RoleId and RoleClaims.RoleId are ON DELETE RESTRICT). UserRoles also
    # references Roles (Id, UserTypeId): the join below uses RoleId only.
    user_roles: Mapped[list["UserRole"]] = relationship(back_populates="role", lazy=LAZY, passive_deletes="all",
                                                        primaryjoin="Role.Id == UserRole.RoleId",
                                                        foreign_keys="UserRole.RoleId")
    claims: Mapped[list["RoleClaim"]] = relationship(back_populates="role", lazy=LAZY, passive_deletes="all")

    __table_args__ = (
        # target of the UserRoles (RoleId, UserTypeId) foreign key: a user's role belongs to the user's user type
        UniqueConstraint("Id", "UserTypeId"),
    )
