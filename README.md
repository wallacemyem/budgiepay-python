# BudgiePay for Python

Official Python client for [BudgiePay](https://budgiepay.online): request exact amounts of USDT and USDC, send customers to a hosted payment page, and verify signed webhooks. Python 3.9+, standard library only.

## Install

```bash
pip install https://github.com/wallacemyem/budgiepay-python/releases/download/v0.3.1/budgiepay-0.3.1-py3-none-any.whl
# or
pip install "git+https://github.com/wallacemyem/budgiepay-python@v0.3.1"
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

## Demo mode

Build and test without real money: create a **Demo** key (it starts with `bk_test_`) in the dashboard. Demo payments get no address and never move funds; you finish them yourself, and your webhooks fire exactly as they would for a real payment:

```python
budgie = BudgiePay(api_key=os.environ["BUDGIEPAY_API_KEY"])  # bk_test_...
payment = budgie.create_payment_for_amount("25", "USDT", "tron")
budgie.simulate_payment(payment["id"], "paid")  # or "overpaid", "expired"
```

The hosted payment page of a demo payment has the same buttons. Payments carry `"livemode": False`, and each mode only sees its own payments. When you are ready, swap in a **Live** key (`bk_live_`); nothing else changes.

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
    return {"received": True}, 200  # BudgiePay counts a delivery only with a JSON reply
```

In Django use `request.body` and `request.headers["Budgie-Signature"]`; in FastAPI `await request.body()`. Always pass the raw bytes. Deliveries are at least once: de-duplicate on `event["id"]`.

## Methods

`list_assets`, `find_asset`, `create_payment`, `create_payment_for_amount`, `get_payment`, `list_payments`, `cancel_payment`, `simulate_payment` (demo keys), `is_demo`, `checkout_url`, `create_payment_link`, `list_payment_links`, `payment_link_url`, `list_balances`, `list_withdrawals`, `get_withdrawal`, `send_test_webhook`. Helpers: `to_base_units`, `from_base_units`, `is_final`, `verify_webhook`.

**Rotating the webhook secret:** pass both secrets while the old one may still sign deliveries, `verify_webhook(body, header, [new_secret, old_secret])`, then remove the old one.

**Handling webhooks safely:**
- Treat a webhook as a sign that the payment changed: fetch it with `client.get_payment(id)` and act on its current state. Retries mean an older event can arrive after a newer one.
- Only move an order forward. A paid order never goes back to unpaid because a late event says so.
- Record the event `id` with a unique constraint *before* side effects, and treat a conflict as already handled.
- Answer 200 quickly and do slow work (emails, fulfilment) in a queue, so a slow handler does not time out and get the event delivered again.

Errors raise `BudgiePayError` with `.status`, `.code` and the message.

## License

MIT
