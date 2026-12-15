import re
import unicodedata
import uuid
from decimal import Decimal
from typing import Annotated, Any, Optional

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, Strict

# Database limits (see Models/Entities/ and Data/Migrations/versions/)
MYSQL_INT_MAX = 2_147_483_647
NAME_MAX_LENGTH = 100            # Users.LastName / Users.FirstName, Staff.Position, Roles.Name
EMAIL_MAX_LENGTH = 254           # RFC 5321 limit (Users.Email column is 255)
ADDRESS_MAX_LENGTH = 255         # Customers.Address
ACCOUNT_TYPE_NAME_MAX_LENGTH = 50  # AccountTypes.Type
USER_TYPE_NAME_MAX_LENGTH = 50   # UserTypes.Name
CODE_MAX_LENGTH = 50             # Code of the lookup tables (Roles, UserTypes, AccountTypes, TransactionTypes, ...)
CLAIM_TYPE_MAX_LENGTH = 100      # UserClaims.ClaimType / RoleClaims.ClaimType
CLAIM_VALUE_MAX_LENGTH = 255     # UserClaims.ClaimValue / RoleClaims.ClaimValue (e.g. an endpoint)
DESCRIPTION_MAX_LENGTH = 255     # Transactions.Description
SEARCH_TERM_MAX_LENGTH = 255     # longest searchable column (Users.Email)
ACCOUNT_NUMBER_LENGTH = 10       # Accounts.AccountNumber
AMOUNT_MAX_DIGITS = 10           # DECIMAL(10, 2)
AMOUNT_DECIMAL_PLACES = 2
MAX_AMOUNT = Decimal("99999999.99")  # largest value DECIMAL(10, 2) can hold
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_BYTES = 72          # bcrypt only uses the first 72 bytes

# Most items one request may create, change or delete at once (e.g. roles, claims).
MAX_BATCH_SIZE = 100

# HTTP methods an endpoint claim can start with, e.g. "GET /api/accounts".
HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})

DEFAULT_PAGE = 1
DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 50

_PERSON_NAME_PATTERN = re.compile(r"^[^\W\d_]+(?:(?:[ '’\-]|\. ?)[^\W\d_]+)*\.?$")
_EMAIL_PATTERN = re.compile(
    r"^(?=.{1,64}@)"
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_ACCOUNT_NUMBER_PATTERN = re.compile(rf"^[0-9]{{{ACCOUNT_NUMBER_LENGTH}}}$")
_CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*$")
_TWO_PLACES = Decimal("0.01")


class BaseRequest(BaseModel):
    """Common configuration shared by every request model."""

    model_config = ConfigDict(
        extra="forbid",               # unknown / misspelled fields raise instead of being silently dropped
        frozen=True,                  # requests are not mutated after construction
        hide_input_in_errors=True,    # never echo submitted values (e.g. passwords) in error messages
    )


# ---------------------------------------------------------------------------
# Normalisers (run before type validation)
# ---------------------------------------------------------------------------

def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _strip_to_none(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _strip_and_lower(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


def _strip_and_upper(value: Any) -> Any:
    return value.strip().upper() if isinstance(value, str) else value


def normalise_claim_type(value: Any) -> Any:
    """A claim type in its canonical form: surrounding whitespace removed, lower case (e.g. " Endpoint " ->
    "endpoint")."""
    return value.strip().lower() if isinstance(value, str) else value


def normalise_claim_value(value: Any) -> Any:
    """A claim value (an endpoint) in its canonical form, so that one endpoint is always stored - and later compared -
    the same way, whatever database and collation:

    * "<METHOD> <path>": the HTTP method in upper case, the path in lower case without a trailing "/" (the root "/"
      stays), e.g. " get  /API/Accounts/ " -> "GET /api/accounts";
    * any other value (e.g. an endpoint name): whitespace collapsed to single spaces, lower case, e.g.
      "Accounts.Read" -> "accounts.read".
    """
    if not isinstance(value, str):
        return value
    words = value.split()
    if len(words) == 2 and words[0].upper() in HTTP_METHODS:
        method, path = words[0].upper(), words[1].lower()
        if len(path) > 1:
            path = path.rstrip("/") or "/"
        return f"{method} {path}"
    return " ".join(words).lower()


def _reject_inexact_amount(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("amount must be a number, not a boolean")
    if isinstance(value, float):
        raise ValueError("amount must be given as a Decimal, int or numeric string, not a float")
    return value


def _reject_non_text_guid(value: Any) -> Any:
    # pydantic's UUID type would also accept raw bytes; identifiers must be a UUID or its text form
    if isinstance(value, (uuid.UUID, str)):
        return value
    raise ValueError("must be a UUID or a UUID string")


# ---------------------------------------------------------------------------
# Validators (run after type validation)
# ---------------------------------------------------------------------------

def _without_combining_marks(value: str) -> Optional[str]:
    """Drop combining marks that follow a letter (e.g. Devanagari/Tamil vowel signs); None if a mark is misplaced."""
    result = []
    follows_letter = False
    for char in value:
        category = unicodedata.category(char)
        if category.startswith("M"):
            if not follows_letter:
                return None
            continue
        result.append(char)
        follows_letter = category.startswith("L")
    return "".join(result)


def _validate_person_name(value: str) -> str:
    value = unicodedata.normalize("NFC", value)
    base_letters = _without_combining_marks(value)
    if base_letters is None or not _PERSON_NAME_PATTERN.match(base_letters):
        raise ValueError(
            "must start with a letter and contain only letters, single spaces, hyphens, apostrophes or periods"
        )
    return value


def _validate_email(value: str) -> str:
    if not _EMAIL_PATTERN.match(value):
        raise ValueError("must be a valid email address")
    return value


def _validate_account_number(value: str) -> str:
    if not _ACCOUNT_NUMBER_PATTERN.match(value):
        raise ValueError(f"must be exactly {ACCOUNT_NUMBER_LENGTH} digits")
    return value


def _validate_code(value: str) -> str:
    if not _CODE_PATTERN.match(value):
        raise ValueError("must start with a letter and contain only letters, digits and single underscores "
                         "between them (e.g. SUPER_ADMIN)")
    return value


def _validate_password(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    if len(value.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise ValueError(f"must not be longer than {PASSWORD_MAX_BYTES} bytes")
    return value


def _distinct(values: list[Any]) -> list[Any]:
    if len(set(values)) != len(values):
        raise ValueError("must not contain the same value twice")
    return values


def _quantize_amount(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES)


# ---------------------------------------------------------------------------
# Reusable field types
# ---------------------------------------------------------------------------

# Note: in these types Strict()/Field(...) must come before BeforeValidator. Otherwise pydantic applies the
# constraints as a generic check after validation: string limits report "Value should have at most N items"
# instead of "String should have at most N characters", and the Decimal whole-digit check is dropped.

# Integer keys: lookup / selection entities (Roles, UserTypes, AccountTypes, TransactionTypes, TransactionModes,
# TransactionStatuses).
PositiveId = Annotated[int, Strict(), Field(gt=0, le=MYSQL_INT_MAX)]

# GUID keys: main entities (Users, Customers, Staff, UserRoles, UserClaims, RoleClaims, Accounts, Transactions). Accepts
# a UUID or its string form.
GuidId = Annotated[uuid.UUID, BeforeValidator(_reject_non_text_guid)]

PersonName = Annotated[
    str,
    Strict(),
    Field(min_length=1, max_length=NAME_MAX_LENGTH),
    BeforeValidator(_strip),
    AfterValidator(_validate_person_name),
]

EmailAddress = Annotated[
    str,
    Strict(),
    Field(min_length=3, max_length=EMAIL_MAX_LENGTH),
    BeforeValidator(_strip_and_lower),
    AfterValidator(_validate_email),
]

AccountNumber = Annotated[
    str,
    Strict(),
    BeforeValidator(_strip),
    AfterValidator(_validate_account_number),
]

# Use with Field(repr=False) on the model field so the value never appears in repr()/logs.
Password = Annotated[
    str,
    Strict(),
    Field(min_length=PASSWORD_MIN_LENGTH),
    AfterValidator(_validate_password),
]

Amount = Annotated[
    Decimal,
    Field(gt=0, le=MAX_AMOUNT, max_digits=AMOUNT_MAX_DIGITS, decimal_places=AMOUNT_DECIMAL_PLACES),
    BeforeValidator(_reject_inexact_amount),
    AfterValidator(_quantize_amount),
]


# Optional free text: surrounding whitespace removed, blank input becomes None.
Description = Annotated[
    Optional[Annotated[str, Strict(), Field(max_length=DESCRIPTION_MAX_LENGTH)]],
    BeforeValidator(_strip_to_none),
]

SearchTerm = Annotated[
    Optional[Annotated[str, Strict(), Field(max_length=SEARCH_TERM_MAX_LENGTH)]],
    BeforeValidator(_strip_to_none),
]

# Required free text: surrounding whitespace removed, must not be blank.
Address = Annotated[str, Strict(), Field(min_length=1, max_length=ADDRESS_MAX_LENGTH), BeforeValidator(_strip)]

Position = Annotated[str, Strict(), Field(min_length=1, max_length=NAME_MAX_LENGTH), BeforeValidator(_strip)]

RoleName = Annotated[str, Strict(), Field(min_length=1, max_length=NAME_MAX_LENGTH), BeforeValidator(_strip)]

AccountTypeName = Annotated[
    str, Strict(), Field(min_length=1, max_length=ACCOUNT_TYPE_NAME_MAX_LENGTH), BeforeValidator(_strip)
]

UserTypeName = Annotated[
    str, Strict(), Field(min_length=1, max_length=USER_TYPE_NAME_MAX_LENGTH), BeforeValidator(_strip)
]

# The stable identifier of a row of a lookup table (Roles, UserTypes, AccountTypes, ...), e.g. "SUPER_ADMIN": given
# when the row is created and never changed afterwards, so it is only part of the requests that create a row, never of
# those that edit one. Normalised to upper case.
Code = Annotated[
    str,
    Strict(),
    Field(min_length=1, max_length=CODE_MAX_LENGTH),
    BeforeValidator(_strip_and_upper),
    AfterValidator(_validate_code),
]

# A claim: its type (e.g. "endpoint") and its value (e.g. the endpoint it gives access to), both normalised to their
# canonical form (normalise_claim_type / normalise_claim_value), so a claim is unique whatever case it was given in.
ClaimType = Annotated[str, Strict(), Field(min_length=1, max_length=CLAIM_TYPE_MAX_LENGTH),
                      BeforeValidator(normalise_claim_type)]
ClaimValue = Annotated[str, Strict(), Field(min_length=1, max_length=CLAIM_VALUE_MAX_LENGTH),
                       BeforeValidator(normalise_claim_value)]

# Keys of several rows at once (e.g. roles to delete, claims to deactivate): at least one, at most MAX_BATCH_SIZE,
# each once.
PositiveIds = Annotated[list[PositiveId], Field(min_length=1, max_length=MAX_BATCH_SIZE), AfterValidator(_distinct)]
GuidIds = Annotated[list[GuidId], Field(min_length=1, max_length=MAX_BATCH_SIZE), AfterValidator(_distinct)]
