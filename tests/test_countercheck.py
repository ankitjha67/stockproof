import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app import CaseStore
from countercheck.language import EXAMPLES, classify
from countercheck.triage import SCENARIOS, extract, triage


# Separate prompts for a reproducible smoke benchmark. These are synthetic
# paraphrases, with no claims about merchant traffic or production accuracy.
HELD_OUT = (
    ("The buyer's QR transfer succeeded but there was no beep from the shop speaker.", "confirmation"),
    ("Customer ke phone pe paid dikha lekin hamare Soundbox ne awaz nahi di.", "confirmation"),
    ("दुकान में क्यूआर स्कैन हुआ और भुगतान सफल था पर साउंडबॉक्स चुप है।", "confirmation"),
    ("My account was debited but the seller's UPI transfer is still processing.", "pending"),
    ("Paisa cut gaya hai aur transaction pending dikha raha hai.", "pending"),
    ("भुगतान अटक गया है और मेरे खाते से रकम कट चुकी है।", "pending"),
    ("I retried the same bill and now I have two successful payment receipts.", "duplicate"),
    ("Grahak ne ek hi bill ke liye do baar paisa de diya.", "duplicate"),
    ("ग्राहक ने एक खरीद के लिए दो बार पैसे भेजे।", "duplicate"),
    ("I returned the item last week and my refund credit is missing.", "refund"),
    ("Item wapas kar diya, refund account mein kab dikhega?", "refund"),
    ("सामान लौटाने के बाद रिफंड अभी खाते में नहीं आया।", "refund"),
    ("Can I see the price of a replacement charger?", "unknown"),
    ("Business loan ka interest rate kya hai?", "unknown"),
    ("कल दुकान कितने बजे खुलेगी?", "unknown"),
    ("Help me plan a weekend bike ride to Jaipur.", "unknown"),
)


class CountercheckTest(unittest.TestCase):
    def test_dashboard_scenarios(self):
        outcomes = [triage(case["report"])["outcome"] for case in SCENARIOS]
        self.assertEqual(outcomes, ["received", "pending", "duplicate", "ambiguous"])

    def test_exact_reference_with_wrong_amount_is_not_verified(self):
        result = triage("Soundbox did not speak after ₹420.50, UPI reference 602419081246.")
        self.assertEqual((result["outcome"], result["fields"]["amount"]), ("conflict", 42050))

    def test_single_candidate_without_reference_stays_unverified(self):
        result = triage("Soundbox did not announce the payment of Rs 730 at 12:46 PM.")
        self.assertEqual(result["outcome"], "ambiguous")
        self.assertEqual(len(result["matches"]), 1)

    def test_failed_transfer_requires_review(self):
        result = triage("Payment failed but the customer's bank was debited ₹1,249.50. Reference 602419081275.")
        self.assertEqual(result["outcome"], "failed")

    def test_indic_digits_and_local_time(self):
        fields = extract("₹८६० समय ११:१८, UPI संदर्भ ६०२४१९०८१२५७।")
        self.assertEqual(fields, {"amount": 86000, "time": "11:18", "references": ["602419081257"]})

    def test_amount_limits_prevent_storage_overflow(self):
        self.assertIsNone(extract("₹" + "8" * 100)["amount"])

    def test_reference_alone_cannot_route_an_unknown_report(self):
        with patch("countercheck.triage.classify", return_value={"intent": "unknown", "score": 0.0}):
            self.assertEqual(triage(SCENARIOS[0]["report"])["outcome"], "unknown")

    def test_exact_reference_for_unrecognized_merchant_requires_review(self):
        result = triage("Soundbox did not speak, customer showed payment success. UPI reference 602419000000.")
        self.assertEqual((result["outcome"], result["matches"]), ("conflict", []))

    def test_duplicate_requires_two_distinct_records(self):
        result = triage("Customer paid twice for the same bill. UPI references 602419081263 and 602419081263.")
        self.assertEqual(result["outcome"], "conflict")

    def test_multiple_saves_produce_one_persistent_case(self):
        database = Path(__file__).resolve().parents[1] / ".runtime" / f"test-{uuid4().hex}.sqlite3"
        try:
            store = CaseStore(database)
            report = SCENARIOS[1]["report"]
            result = triage(report)
            with ThreadPoolExecutor(max_workers=6) as pool:
                receipts = list(pool.map(lambda _: store.save(report, result), range(6)))
            self.assertEqual(sum(created for _, created in receipts), 1)
            fresh = CaseStore(store.path)
            self.assertEqual(len(fresh.list()), 1)
            self.assertEqual(fresh.list()[0]["state"], "Queued")
            self.assertNotIn(report, str(fresh.list()))
        finally:
            database.unlink(missing_ok=True)

    def test_held_out_smoke_benchmark(self):
        training = {sentence for examples in EXAMPLES.values() for sentence in examples}
        failures = [(prompt, expected, classify(prompt)["intent"]) for prompt, expected in HELD_OUT
                    if prompt in training or classify(prompt)["intent"] != expected]
        self.assertGreaterEqual(len(HELD_OUT) - len(failures), 13, failures)


if __name__ == "__main__":
    unittest.main()
