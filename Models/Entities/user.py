import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Models.Entities.base_entity import LAZY, BaseEntity
from Models.Entities.column_types import GUID, uuid7

if TYPE_CHECKING:
    from Models.Entities.staff import Staff
    from Models.Entities.account import Account
    from Models.Entities.customer import Customer
    from Models.Entities.transaction import Transaction
    from Models.Entities.user_claim import UserClaim
    from Models.Entities.user_role import UserRole
    from Models.Entities.user_type import UserType


class User(BaseEntity):
    __tablename__ = "Users"

    Id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid7)
    LastName: Mapped[str] = mapped_column(String(100))
    FirstName: Mapped[str] = mapped_column(String(100))
    Email: Mapped[str] = mapped_column(String(255), unique=True)
    # Every user belongs to exactly one user type (e.g. customer or staff).
    UserTypeId: Mapped[int] = mapped_column(Integer, ForeignKey("UserTypes.Id", ondelete="RESTRICT"), index=True)
    Password: Mapped[str] = mapped_column(String(255))
    Active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    user_type: Mapped["UserType"] = relationship(back_populates="users", lazy=LAZY)
    # The user's role (UserRoles.UserId is unique: one role per user) and the claims given to the user in addition
    # to the claims of that role.
    user_role: Mapped[Optional["UserRole"]] = relationship(back_populates="user", lazy=LAZY, passive_deletes="all",
                                                           primaryjoin="User.Id == UserRole.UserId",
                                                           foreign_keys="UserRole.UserId")
    claims: Mapped[list["UserClaim"]] = relationship(back_populates="user", lazy=LAZY, passive_deletes="all")

    # A user cannot be deleted while it still has a staff/customer record, a role, claims, accounts or transactions
    # (all of those foreign keys are ON DELETE RESTRICT); the ORM leaves that check to the database.
    # Staff and Customers also reference Users (Id, UserTypeId): the joins below use UserId only.
    staff: Mapped[Optional["Staff"]] = relationship(back_populates="user", lazy=LAZY, passive_deletes="all",
                                                    primaryjoin="User.Id == Staff.UserId",
                                                    foreign_keys="Staff.UserId")
    customer: Mapped[Optional["Customer"]] = relationship(back_populates="user", lazy=LAZY, passive_deletes="all",
                                                          primaryjoin="User.Id == Customer.UserId",
                                                          foreign_keys="Customer.UserId")
    accounts: Mapped[list["Account"]] = relationship(back_populates="user", lazy=LAZY, passive_deletes="all")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="user", lazy=LAZY,
                                                             passive_deletes="all",
                                                             foreign_keys="Transaction.UserId")
    sent_transactions: Mapped[list["Transaction"]] = relationship(back_populates="sender", lazy=LAZY,
                                                                  passive_deletes="all",
                                                                  foreign_keys="Transaction.SenderId")

    __table_args__ = (
        # target of the Staff / Customers / UserRoles (UserId, UserTypeId) foreign keys: a staff record belongs to a
        # user of the staff user type, a customer record to a user of the customer user type, and a user's role to the
        # user's user type
        UniqueConstraint("Id", "UserTypeId"),
    )
