import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.user import User


class UserClaim(BaseEntity):
    """A claim (permission, e.g. to an endpoint) given to a user in addition to the claims of the user's role."""

    __tablename__ = "UserClaims"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    UserId: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("Users.Id", ondelete="RESTRICT"))
    ClaimType: Mapped[str] = mapped_column(String(100))
    ClaimValue: Mapped[str] = mapped_column(String(255))
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    user: Mapped["User"] = relationship(back_populates="claims", lazy=LAZY)

    __table_args__ = (
        # a claim is given to a user once; also serves as the index for the UserId foreign key
        UniqueConstraint("UserId", "ClaimType", "ClaimValue"),
    )
