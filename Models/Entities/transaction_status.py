from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from Models.Entities.base_entity import BaseEntity


class TransactionStatus(BaseEntity):
    __tablename__ = "TransactionStatuses"

    Id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # A stable identifier, set when the row is created and never changed (the seeding recognises its rows by it);
    # the name can be changed.
    Code: Mapped[str] = mapped_column(String(50), unique=True)
    Name: Mapped[str] = mapped_column(String(50), unique=True)
