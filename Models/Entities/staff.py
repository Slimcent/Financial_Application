import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Constants.app_constants import AppConstants
from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.user import User


class Staff(BaseEntity):
    __tablename__ = "Staff"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    UserId: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("Users.Id", ondelete="RESTRICT"),
                                              unique=True)  # one staff record per user
    # Always the staff user type; together with UserId, a foreign key to Users (Id, UserTypeId): see __table_args__.
    UserTypeId: Mapped[int] = mapped_column(Integer, default=AppConstants.StaffUserTypeId,
                                            server_default=str(AppConstants.StaffUserTypeId))
    Position: Mapped[str] = mapped_column(String(100))

    # Joined on UserId only (Staff also has the composite foreign key to Users (Id, UserTypeId)).
    user: Mapped["User"] = relationship(back_populates="staff", lazy=LAZY, primaryjoin="Staff.UserId == User.Id",
                                        foreign_keys=[UserId])

    __table_args__ = (
        # The user of a staff record is of the staff user type.
        ForeignKeyConstraint(["UserId", "UserTypeId"], ["Users.Id", "Users.UserTypeId"], ondelete="RESTRICT"),
        Index(None, "UserId", "UserTypeId"),
        CheckConstraint(f"UserTypeId = {AppConstants.StaffUserTypeId}", name="user_type_staff"),
    )
