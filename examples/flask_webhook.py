# Receive BudgiePay webhooks in Flask.
import os

from flask import Flask, request

from budgiepay import WebhookSignatureError, is_final, verify_webhook

app = Flask(__name__)


@app.post("/webhooks/budgiepay")
def budgiepay_webhook():
    try:
        event = verify_webhook(request.get_data(), request.headers.get("Budgie-Signature"),
                               os.environ["BUDGIEPAY_WEBHOOK_SECRET"])
    except WebhookSignatureError:
        return "", 400
    # Delivery is at least once: de-duplicate on event["id"] before acting.
    if event["type"].startswith("payment.") and is_final(event["data"]):
        print(f"Order {event['data']['reference']} is paid")
    return {"received": True}, 200  # BudgiePay counts a delivery only with a JSON reply
