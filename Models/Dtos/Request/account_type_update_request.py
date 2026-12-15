from Models.Dtos.Request.base_request import AccountTypeName, BaseRequest


class AccountTypeUpdateRequest(BaseRequest):
    """Rename an account type. The code of an account type is not changed by this request."""

    name: AccountTypeName
