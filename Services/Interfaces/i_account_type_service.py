"""Contract of the account type service.

Every method is given the caller's unit of work, which must be active (``async with``). Methods that change data
save their changes through it before they return. Errors are raised as the domain errors in Services/Exceptions.
"""
from abc import ABC, abstractmethod

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Models.Dtos.Request.account_type_create_request import AccountTypeCreateRequest
from Models.Dtos.Request.account_type_update_request import AccountTypeUpdateRequest
from Models.Dtos.Response.account_type_response import AccountTypeResponse


class IAccountTypeService(ABC):

    @abstractmethod
    async def get_all_account_types(self, unit_of_work: IUnitOfWork) -> list[AccountTypeResponse]:
        """Every account type, ordered by Id."""

    @abstractmethod
    async def get_account_type_by_id(self, unit_of_work: IUnitOfWork, account_type_id: int) -> AccountTypeResponse:
        """The account type with this Id. Raises NotFoundError."""

    @abstractmethod
    async def add_account_type(self, unit_of_work: IUnitOfWork,
                               request: AccountTypeCreateRequest) -> AccountTypeResponse:
        """Add an account type with its code and name; returns it with its new Id. Raises ConflictError if the code
        or the name is in use."""

    @abstractmethod
    async def update_account_type(self, unit_of_work: IUnitOfWork, account_type_id: int,
                                  request: AccountTypeUpdateRequest) -> AccountTypeResponse:
        """Rename an account type (its code never changes). Raises NotFoundError, or ConflictError if another type
        has the name."""

    @abstractmethod
    async def delete_account_type(self, unit_of_work: IUnitOfWork, account_type_id: int) -> None:
        """Delete an account type. Raises NotFoundError, BusinessRuleError for a seeded account type (recognised by
        its code; the application relies on it), or DeleteRestrictedError if accounts use it."""
