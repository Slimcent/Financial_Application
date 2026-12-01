import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.Roles import Role


class RoleClaim(BaseEntity):
    """A claim (permission, e.g. to an endpoint) of a role: every user with the role has it."""

    __tablename__ = "RoleClaims"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    RoleId: Mapped[int] = mapped_column(Integer, ForeignKey("Roles.Id", ondelete="RESTRICT"))
    ClaimType: Mapped[str] = mapped_column(String(100))
    ClaimValue: Mapped[str] = mapped_column(String(255))
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    role: Mapped["Role"] = relationship(back_populates="claims", lazy=LAZY)

    __table_args__ = (
        # a claim is given to a role once; also serves as the index for the RoleId foreign key
        UniqueConstraint("RoleId", "ClaimType", "ClaimValue"),
    )
