import json
import unittest

from budgiepay import (BudgiePay, BudgiePayError, WebhookSignatureError, from_base_units, is_final,
                       to_base_units, verify_webhook)

BODY = b'{"id":"evt_1","type":"payment.paid"}'
SIG = "t=1700000000,v1=efa51d9ca3a76699a91b6338ee3c81b938c6da8aea8f4080480d00aedf20efab"


class AmountTest(unittest.TestCase):
    def test_conversion(self):
        self.assertEqual(to_base_units("25.5", 6), "25500000")
        self.assertEqual(to_base_units("12,5", 18), "12500000000000000000")
        self.assertEqual(to_base_units("0.000001", 6), "1")
        self.assertRaises(ValueError, to_base_units, "1.0000001", 6)
        self.assertRaises(ValueError, to_base_units, "-1", 6)
        self.assertRaises(ValueError, to_base_units, "ten", 6)
        self.assertEqual(from_base_units("25500000", 6), "25.5")
        self.assertEqual(from_base_units("7000000", 6), "7")
        self.assertEqual(from_base_units("1", 6), "0.000001")


class WebhookTest(unittest.TestCase):
    def test_verify(self):
        self.assertEqual(verify_webhook(BODY, SIG, "whsec_test", now=1700000100)["type"], "payment.paid")
        for secret, body, now in [("wrong", BODY, 1700000100), ("whsec_test", BODY + b" ", 1700000100),
                                  ("whsec_test", BODY, 1700001000)]:
            with self.assertRaises(WebhookSignatureError):
                verify_webhook(body, SIG, secret, now=now)
        with self.assertRaises(WebhookSignatureError):
            verify_webhook(BODY, None, "whsec_test")

    def test_rotation(self):
        self.assertEqual(verify_webhook(BODY, SIG, ["whsec_new", "whsec_test"], now=1700000100)["id"], "evt_1")
        for secrets in (["whsec_a", "whsec_b"], []):
            with self.assertRaises(WebhookSignatureError):
                verify_webhook(BODY, SIG, secrets, now=1700000100)
        v1 = SIG.split("v1=")[1]
        two = "t=1700000000,v1=" + "0" * 64 + ",v1=" + v1
        self.assertEqual(verify_webhook(BODY, two, "whsec_test", now=1700000100)["id"], "evt_1")
        with self.assertRaises(WebhookSignatureError):
            verify_webhook(BODY, "t=1700000000,v1=" + "0" * 64, "whsec_test", now=1700000100)


class ClientTest(unittest.TestCase):
    def test_requests(self):
        calls = []

        def transport(method, url, headers, body):
            calls.append((method, url, headers, body))
            if url.endswith("/supported-assets"):
                return 200, json.dumps([{"id": "a1", "symbol": "USDT", "network": "tron", "decimals": 6,
                                         "status": "enabled"}])
            if method == "POST":
                return 201, json.dumps({"id": "p1", "status": "awaiting_payment", "checkout_token": "tok"})
            return 404, json.dumps({"error": {"code": "not_found", "message": "resource not found"}})

        b = BudgiePay("bk_test_x", transport=transport)
        p = b.create_payment_for_amount("25.5", "usdt", "tron", reference="order-1", idempotency_key="order-1")
        self.assertEqual(b.checkout_url(p), "https://budgiepay.online/pay/tok")
        _, _, headers, body = calls[1]
        self.assertEqual(headers["Authorization"], "Bearer bk_test_x")
        self.assertEqual(headers["Idempotency-Key"], "order-1")
        self.assertEqual(json.loads(body), {"asset_id": "a1", "amount": "25500000", "reference": "order-1"})
        self.assertNotIn("Authorization", calls[0][2])
        with self.assertRaises(BudgiePayError) as e:
            b.get_payment("nope")
        self.assertEqual((e.exception.status, e.exception.code), (404, "not_found"))
        self.assertFalse(is_final({"status": "confirming"}))
        self.assertTrue(b.is_demo)
        self.assertFalse(BudgiePay("bk_live_x").is_demo)
        b.simulate_payment("p1", "paid")
        method, url, _, body = calls[-1]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/api/v1/payment-intents/p1/simulate"))
        self.assertEqual(json.loads(body), {"outcome": "paid"})


if __name__ == "__main__":
    unittest.main()
