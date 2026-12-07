"""Access-control policy: roles, permissions and the authenticated principal.

The policy is deny-by-default. A role that is not listed here, or a user with no role,
gets no permissions at all.
"""

from dataclasses import dataclass
from enum import StrEnum


class Permission(StrEnum):
    READ_CUSTOMER_PII = "customer_pii:read"
    READ_CUSTOMER_ORDERS = "customer_orders:read"
    READ_ORDER_AGGREGATES = "order_aggregates:read"


class Role(StrEnum):
    PII_READER = "pii_reader"  # Mock User 1: may see customer-specific data, incl. PII
    SUPPORT_BASIC = "support_basic"  # Mock User 2: aggregate, non-identifying data only


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    Role.PII_READER: frozenset(
        {
            Permission.READ_CUSTOMER_PII,
            Permission.READ_CUSTOMER_ORDERS,
            Permission.READ_ORDER_AGGREGATES,
        }
    ),
    Role.SUPPORT_BASIC: frozenset({Permission.READ_ORDER_AGGREGATES}),
}


@dataclass(frozen=True, slots=True)
class Principal:
    """The verified identity behind a request. Built only from the identity provider's
    response, never from anything the user or the LLM says."""

    user_id: str
    email: str
    name: str
    role: str
    tenant: str

    @property
    def permissions(self) -> frozenset[Permission]:
        return ROLE_PERMISSIONS.get(self.role, frozenset())

    def can(self, permission: Permission) -> bool:
        return permission in self.permissions
