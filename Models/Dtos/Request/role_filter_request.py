from typing import Annotated, Optional

from pydantic import Strict

from Models.Dtos.Request.base_request import PositiveId
from Models.Dtos.Request.pagination_request import PaginationRequest


class RoleFilterRequest(PaginationRequest):
    """One page of roles, filtered. Every filter is optional; None means "any".

    * ``active``: only active (True) or only inactive (False) roles;
    * ``user_type_id``: only the roles of one user type;
    * ``search_term`` (inherited): part of the role's code or name, case-insensitive.
    """

    active: Optional[Annotated[bool, Strict()]] = None
    user_type_id: Optional[PositiveId] = None
