from Models.Dtos.Request.base_request import AccountTypeName, BaseRequest, Code


class AccountTypeCreateRequest(BaseRequest):
    """A new account type: its code (a stable identifier that cannot be changed later) and its name."""

    code: Code
    name: AccountTypeName
