# BudgiePay for Python

Official Python client for [BudgiePay](https://budgiepay.online): request exact amounts of USDT and USDC, send customers to a hosted payment page, and verify signed webhooks. Python 3.9+, standard library only.

## Install

```bash
pip install https://github.com/wallacemyem/budgiepay-python/releases/download/v0.1.0/budgiepay-0.1.0-py3-none-any.whl
# or
pip install "git+https://github.com/wallacemyem/budgiepay-python@v0.1.0"
```

## Take a payment

```python
import os
from budgiepay import BudgiePay

budgie = BudgiePay(api_key=os.environ["BUDGIEPAY_API_KEY"])
payment = budgie.create_payment_for_amount(
    "25.50", "USDT", "tron",
    reference="order-1042", description="Order #1042", idempotency_key="order-1042",
)
print(budgie.checkout_url(payment))  # send your customer here
```

Create the key in the dashboard under **API keys & webhooks** with `payments:read` and `payments:write`.

## Check a payment

```python
from budgiepay import is_final

if is_final(budgie.get_payment(payment["id"])):
    ...  # paid or overpaid. "confirming" is not final.
```

## Webhooks (Flask, Django, FastAPI…)

```python
from budgiepay import verify_webhook, is_final, WebhookSignatureError

@app.post("/webhooks/budgiepay")
def budgiepay_webhook():
    try:
        event = verify_webhook(request.get_data(), request.headers.get("Budgie-Signature"),
                               os.environ["BUDGIEPAY_WEBHOOK_SECRET"])
    except WebhookSignatureError:
        return "", 400
    if event["type"].startswith("payment.") and is_final(event["data"]):
        mark_order_paid(event["data"]["reference"])
    return "", 200
```

In Django use `request.body` and `request.headers["Budgie-Signature"]`; in FastAPI `await request.body()`. Always pass the raw bytes. Deliveries are at least once: de-duplicate on `event["id"]`.

## Methods

`list_assets`, `find_asset`, `create_payment`, `create_payment_for_amount`, `get_payment`, `list_payments`, `cancel_payment`, `checkout_url`, `create_payment_link`, `list_payment_links`, `payment_link_url`, `list_balances`, `list_withdrawals`, `get_withdrawal`, `send_test_webhook`. Helpers: `to_base_units`, `from_base_units`, `is_final`, `verify_webhook`.

Errors raise `BudgiePayError` with `.status`, `.code` and the message.

## License

MIT
