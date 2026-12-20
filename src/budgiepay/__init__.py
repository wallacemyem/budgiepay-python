"""Official Python client for the BudgiePay API.

    from budgiepay import BudgiePay
    budgie = BudgiePay(api_key=os.environ["BUDGIEPAY_API_KEY"])
    payment = budgie.create_payment_for_amount("25.50", "USDT", "tron", reference="order-1042",
                                               idempotency_key="order-1042")
    print(budgie.checkout_url(payment))

Amounts in API payloads are base units as decimal strings ("12500000" is
12.5 USDT on TRON). Use to_base_units / from_base_units to convert.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Optional, Sequence, Union

__all__ = [
    "BudgiePay",
    "BudgiePayError",
    "WebhookSignatureError",
    "to_base_units",
    "from_base_units",
    "is_final",
    "verify_webhook",
]
__version__ = "0.3.1"

DEFAULT_API_BASE = "https://api.budgiepay.online"
DEFAULT_APP_BASE = "https://budgiepay.online"

# transport(method, url, headers, body) -> (status, text)
Transport = Callable[[str, str, dict, Optional[bytes]], "tuple[int, str]"]


class BudgiePayError(Exception):
    """An error response from the API."""

    def __init__(self, message: str, status: int, code: str, details: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details


class WebhookSignatureError(Exception):
    pass


def to_base_units(amount: str, decimals: int) -> str:
    """"25.5" with 6 decimals -> "25500000". Raises ValueError on too many decimals."""
    s = str(amount).strip().replace(",", ".")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"Invalid amount: {amount}") from None
    if not s.replace(".", "", 1).isdigit():
        raise ValueError(f"Invalid amount: {amount}")
    units = d.scaleb(decimals)
    if units != units.to_integral_value():
        raise ValueError(f"Amount has more than {decimals} decimals: {amount}")
    return str(int(units))


def from_base_units(units: str, decimals: int) -> str:
    """"25500000" with 6 decimals -> "25.5"."""
    if not str(units).isdigit():
        raise ValueError(f"Invalid base units: {units}")
    d = Decimal(int(units)).scaleb(-decimals)
    text = format(d, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def is_final(payment: dict) -> bool:
    """Only paid and overpaid are final. Confirming is not."""
    return payment.get("status") in ("paid", "overpaid")


def verify_webhook(raw_body: Union[bytes, str], signature_header: Optional[str],
                   secret: Union[str, Sequence[str]],
                   tolerance_seconds: int = 300, now: Optional[int] = None) -> dict:
    """Verify a webhook and return the decoded event.

    Pass the raw request body exactly as received and the Budgie-Signature header.
    ``secret`` may be a list: while rotating, pass ``[new_secret, old_secret]``
    and remove the old one afterwards. Every ``v1`` signature in the header is
    checked, and one match is enough.
    """
    if not signature_header:
        raise WebhookSignatureError("Missing Budgie-Signature header")
    secrets = [s for s in ([secret] if isinstance(secret, str) else list(secret)) if s]
    if not secrets:
        raise WebhookSignatureError("No webhook secret configured")
    t, signatures = "", []
    for part in signature_header.split(","):
        if "=" not in part:
            continue
        key, value = (x.strip() for x in part.split("=", 1))
        if key == "t":
            t = value
        elif key == "v1" and value:
            signatures.append(value.lower())
    if not t.isdigit() or not signatures:
        raise WebhookSignatureError("Malformed Budgie-Signature header")
    if abs((now if now is not None else int(time.time())) - int(t)) > tolerance_seconds:
        raise WebhookSignatureError("Webhook timestamp outside the tolerance")
    body = raw_body.encode() if isinstance(raw_body, str) else raw_body
    expected = [hmac.new(k.encode(), t.encode() + b"." + body, hashlib.sha256).hexdigest() for k in secrets]
    if not any(hmac.compare_digest(e, v) for e in expected for v in signatures):
        raise WebhookSignatureError("Webhook signature does not match")
    return json.loads(body)


def _urllib_transport(timeout: float) -> Transport:
    def send(method: str, url: str, headers: dict, body: Optional[bytes]):
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return res.status, res.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
        except urllib.error.URLError as e:
            raise BudgiePayError(f"Network error: {e.reason}", 0, "network_error") from e
    return send


class BudgiePay:
    def __init__(self, api_key: str, api_base: str = DEFAULT_API_BASE, app_base: str = DEFAULT_APP_BASE,
                 timeout: float = 30, transport: Optional[Transport] = None):
        if not api_key:
            raise ValueError("BudgiePay: api_key is required")
        self.api_key = api_key
        self.api_base = api_base.rstrip("/")
        self.app_base = app_base.rstrip("/")
        self._send = transport or _urllib_transport(timeout)

    def _request(self, method: str, path: str, body: Any = None, idempotency_key: Optional[str] = None,
                 auth: bool = True) -> Any:
        headers = {"Accept": "application/json", "User-Agent": f"budgiepay-python/{__version__}"}
        if auth:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        status, text = self._send(method, self.api_base + path, headers, data)
        payload = json.loads(text) if text else None
        if not 200 <= status < 300:
            err = (payload or {}).get("error", {}) if isinstance(payload, dict) else {}
            raise BudgiePayError(err.get("message", f"HTTP {status}"), status, err.get("code", "http_error"),
                                 err.get("details"))
        return payload

    # Assets
    def list_assets(self) -> list:
        """Every asset on the platform (public). Filter on status == "enabled"."""
        return self._request("GET", "/api/v1/supported-assets", auth=False)

    def find_asset(self, symbol: str, network: str) -> dict:
        for a in self.list_assets():
            if a.get("status") == "enabled" and a["symbol"].upper() == symbol.upper() and a["network"] == network.lower():
                return a
        raise BudgiePayError(f"{symbol} on {network} is not an enabled asset", 404, "asset_not_found")

    # Payments
    def create_payment(self, asset_id: str, amount: str, description: Optional[str] = None,
                       reference: Optional[str] = None, expires_in_minutes: Optional[int] = None,
                       idempotency_key: Optional[str] = None) -> dict:
        body = {"asset_id": asset_id, "amount": amount, "description": description, "reference": reference,
                "expires_in_minutes": expires_in_minutes}
        return self._request("POST", "/api/v1/payment-intents", {k: v for k, v in body.items() if v is not None},
                             idempotency_key)

    def create_payment_for_amount(self, amount: str, symbol: str, network: str, **kwargs: Any) -> dict:
        """Create a payment from a human amount such as "25.50"."""
        asset = self.find_asset(symbol, network)
        return self.create_payment(asset["id"], to_base_units(amount, asset["decimals"]), **kwargs)

    def get_payment(self, payment_id: str) -> dict:
        return self._request("GET", f"/api/v1/payment-intents/{urllib.parse.quote(payment_id)}")

    def list_payments(self, status: Optional[str] = None, before: Optional[str] = None,
                      limit: Optional[int] = None) -> list:
        qs = urllib.parse.urlencode({k: v for k, v in {"status": status, "before": before, "limit": limit}.items()
                                     if v is not None})
        return self._request("GET", "/api/v1/payment-intents" + (f"?{qs}" if qs else ""))

    def cancel_payment(self, payment_id: str) -> dict:
        return self._request("POST", f"/api/v1/payment-intents/{urllib.parse.quote(payment_id)}/cancel")

    def simulate_payment(self, payment_id: str, outcome: str) -> dict:
        """Demo keys only: finish an open demo payment as "paid", "overpaid"
        (10% more) or "expired". Webhooks are sent as for a real payment.
        A live key gets a 409."""
        return self._request("POST", f"/api/v1/payment-intents/{urllib.parse.quote(payment_id)}/simulate",
                             {"outcome": outcome})

    @property
    def is_demo(self) -> bool:
        """Whether this client uses a demo key (bk_test_): payments move no real money."""
        return self.api_key.startswith("bk_test_")

    def checkout_url(self, payment: dict) -> str:
        return f"{self.app_base}/pay/{payment['checkout_token']}"

    # Links, balances, withdrawals, webhooks
    def create_payment_link(self, asset_id: str, amount: str, description: Optional[str] = None,
                            expires_in_minutes: Optional[int] = None) -> dict:
        body = {"asset_id": asset_id, "amount": amount, "description": description,
                "expires_in_minutes": expires_in_minutes}
        return self._request("POST", "/api/v1/payment-links", {k: v for k, v in body.items() if v is not None})

    def list_payment_links(self) -> list:
        return self._request("GET", "/api/v1/payment-links")

    def payment_link_url(self, link: dict) -> str:
        return f"{self.app_base}/l/{link['token']}"

    def list_balances(self) -> list:
        return self._request("GET", "/api/v1/balances")

    def list_withdrawals(self) -> list:
        return self._request("GET", "/api/v1/withdrawals")

    def get_withdrawal(self, withdrawal_id: str) -> dict:
        return self._request("GET", f"/api/v1/withdrawals/{urllib.parse.quote(withdrawal_id)}")

    def send_test_webhook(self) -> dict:
        return self._request("POST", "/api/v1/webhooks/test")
