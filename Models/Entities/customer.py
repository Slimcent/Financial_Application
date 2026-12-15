import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Constants.app_constants import AppConstants
from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.user import User


class Customer(BaseEntity):
    __tablename__ = "Customers"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    UserId: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("Users.Id", ondelete="RESTRICT"),
                                              unique=True)  # one customer record per user
    # Always the customer user type; together with UserId, a foreign key to Users (Id, UserTypeId): see
    # __table_args__.
    UserTypeId: Mapped[int] = mapped_column(Integer, default=AppConstants.CustomerUserTypeId,
                                            server_default=str(AppConstants.CustomerUserTypeId))
    Address: Mapped[str | None] = mapped_column(String(255))

    # Joined on UserId only (Customers also has the composite foreign key to Users (Id, UserTypeId)).
    user: Mapped["User"] = relationship(back_populates="customer", lazy=LAZY,
                                        primaryjoin="Customer.UserId == User.Id", foreign_keys=[UserId])

    __table_args__ = (
        # The user of a customer record is of the customer user type.
        ForeignKeyConstraint(["UserId", "UserTypeId"], ["Users.Id", "Users.UserTypeId"], ondelete="RESTRICT"),
        Index(None, "UserId", "UserTypeId"),
        CheckConstraint(f"UserTypeId = {AppConstants.CustomerUserTypeId}", name="user_type_customer"),
    )
