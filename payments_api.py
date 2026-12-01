"""A tiny in-process stand-in for the payments API (the resource server).

DEMO-ONLY. A real API would run as an HTTP service and keep the used `jti`
values in a database until the tokens expire.

The rule it enforces:
- Token with `authorization_details`: it must contain exactly one entry (the
  consent screen shows only the first), the payment must match that
  `payment_initiation` entry exactly, and the token can pay only once. "Once"
  is tracked by the token's `jti` claim, which Auth0 adds when the API uses the
  RFC 9068 JWT profile (the default `Auth0` profile has no `jti`).
- Token without `authorization_details`: the `payments:write` scope allows
  any payment. This is the "blank check" that scopes alone produce.

Auth0 checks only the `type` of each authorization_details object, so this
API validates every other field itself.
"""

from decimal import Decimal, InvalidOperation

PAYMENT_TYPE = "payment_initiation"
ALLOWED_FIELDS = {"type", "instructedAmount", "creditorName"}
ALLOWED_AMOUNT_FIELDS = {"amount", "currency"}


class PaymentRejected(Exception):
    """A rejected payment, with a stable `code` the demo can assert on."""

    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


class PaymentsAPI:
    def __init__(self, verify_token):
        self._verify_token = verify_token  # callable: access token -> verified claims
        self._used_jtis = set()  # DEMO-ONLY in-memory record of spent authorizations

    def pay(self, access_token, amount, currency, creditor):
        """Return a message if the payment is accepted, or raise PaymentRejected."""
        claims = self._verify_token(access_token)  # signature, issuer, audience, expiry
        details = claims.get("authorization_details")

        if details is None:
            if "payments:write" in claims.get("scope", "").split():
                return f"accepted by scope payments:write ({amount} {currency} to {creditor})"
            raise PaymentRejected("insufficient_scope", "token has neither payments:write nor authorization_details")

        # The consent screen shows only the first entry, so the API must not honor any other entry.
        if not isinstance(details, list) or len(details) != 1:
            raise PaymentRejected("invalid_authorization_details", "expected exactly one authorization_details entry")

        jti = claims.get("jti")  # unique token ID, present with the RFC 9068 JWT profile
        if not isinstance(jti, str) or not jti:
            raise PaymentRejected("missing_jti", "token has no jti claim (set the API's JWT Profile to RFC 9068)")
        if jti in self._used_jtis:
            raise PaymentRejected("already_used", "this authorization was already used once")

        approved = [_validated(entry) for entry in details if entry.get("type") == PAYMENT_TYPE]
        if not approved:
            raise PaymentRejected("no_payment_authorization", f"token has no {PAYMENT_TYPE} entry")

        requested_amount = _decimal(amount)
        reasons = []
        for entry in approved:
            if entry["creditorName"] != creditor:
                reasons.append("creditor_mismatch")
            elif (_decimal(entry["instructedAmount"]["amount"]) != requested_amount
                  or entry["instructedAmount"]["currency"] != currency):
                reasons.append("amount_mismatch")
            else:
                self._used_jtis.add(jti)
                return f"accepted by authorization_details ({amount} {currency} to {creditor}, once)"

        code = reasons[0] if len(approved) == 1 else "no_matching_authorization"
        raise PaymentRejected(code, f"payment does not match the approved authorization_details ({code})")


def _validated(entry):
    """Strict schema check for one payment_initiation entry."""
    amount = entry.get("instructedAmount")
    if (set(entry) != ALLOWED_FIELDS
            or not isinstance(entry.get("creditorName"), str)
            or not isinstance(amount, dict)
            or set(amount) != ALLOWED_AMOUNT_FIELDS
            or not isinstance(amount.get("amount"), str)
            or not isinstance(amount.get("currency"), str)):
        raise PaymentRejected("invalid_authorization_details", "payment_initiation entry does not match the schema")
    _decimal(amount["amount"])
    return entry


def _decimal(value):
    try:
        number = Decimal(value)
    except (InvalidOperation, TypeError):
        raise PaymentRejected("invalid_amount", f"not a valid amount: {value!r}") from None
    if not number.is_finite() or number <= 0:
        raise PaymentRejected("invalid_amount", f"not a valid amount: {value!r}")
    return number
