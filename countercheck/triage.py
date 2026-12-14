"""Combine language-model output with a read-only synthetic merchant ledger."""

import re
import unicodedata
from decimal import Decimal

from .language import classify


SHOP = "Sharma General Store"
DEMO_DAY = "2026-12-19"
LEDGER = [
    {"reference": "602419081246", "amount": 42000, "time": "10:42", "status": "Received", "counter": "Counter 1"},
    {"reference": "602419081247", "amount": 42000, "time": "10:45", "status": "Received", "counter": "Counter 2"},
    {"reference": "602419081257", "amount": 86000, "time": "11:18", "status": "Pending", "counter": "Counter 1"},
    {"reference": "602419081263", "amount": 27500, "time": "12:02", "status": "Received", "counter": "Counter 1"},
    {"reference": "602419081264", "amount": 27500, "time": "12:04", "status": "Received", "counter": "Counter 1"},
    {"reference": "602419081275", "amount": 124950, "time": "12:23", "status": "Failed", "counter": "Counter 2"},
    {"reference": "602419081280", "amount": 73000, "time": "12:46", "status": "Received", "counter": "Counter 2"},
]

SCENARIOS = [
    {"id": "silent", "label": "Silent Soundbox", "report": "Customer ne ₹420 pay kiya at 10:42. Soundbox nahi bola. UPI reference 602419081246."},
    {"id": "pending", "label": "Debited, pending", "report": "खाते से ₹860 कट गए लेकिन भुगतान अभी लंबित है। समय 11:18, UPI संदर्भ 602419081257।"},
    {"id": "duplicate", "label": "Possible duplicate", "report": "The customer paid ₹275 twice for one bill after retrying. UPI references 602419081263 and 602419081264."},
    {"id": "ambiguous", "label": "Ambiguous match", "report": "Customer paid ₹420 around 10:43 but my Soundbox stayed silent."},
]

INTENTS = {
    "confirmation": "Missing payment confirmation",
    "pending": "Debit or pending transfer",
    "duplicate": "Possible duplicate payment",
    "refund": "Refund status request",
    "unknown": "Needs manual classification",
}

DECISIONS = {
    "received": ("Payment received", "The reference matches a received entry for this merchant. Use that ledger entry to confirm the payment with the customer.", "Save case note"),
    "pending": ("Payment pending", "The ledger is pending. Recheck the payment status before asking the customer to retry. If unresolved, review it through merchant support.", "Queue for review"),
    "failed": ("Payment failed in ledger", "Have the customer check the original transaction in their UPI app. The merchant ledger cannot confirm a bank reversal.", "Queue for review"),
    "duplicate": ("Possible duplicate", "Two referenced payments reached this store. Compare both with the original bill and send the evidence to merchant support for review.", "Queue for review"),
    "refund": ("Refund history needed", "Open the original order and approved refund record before giving the customer an update.", "Queue for review"),
    "ambiguous": ("Ask for a UPI reference", "The available details cannot identify a single verified payment. Ask the customer for the original 12-digit UPI reference and check it again.", "Queue for review"),
    "conflict": ("Evidence conflicts", "The reference and reported details disagree or a reference is missing from this ledger. Check the original payment details before confirming receipt.", "Queue for review"),
    "unknown": ("Manual review needed", "The report could not be assigned to a supported UPI issue. Clarify the customer’s payment problem or route it to the support team.", "Queue for review"),
}

AMOUNT = r"(\d{1,3}(?:,\d{2,3}){1,3}(?:\.\d{1,2})?|\d{1,12}(?:\.\d{1,2})?)(?!\d|[.,]\d)"
REFERENCE_LABEL = r"\b(?:rrns?|(?:upi\s+)?ref(?:erence)?s?(?:\s+(?:number|no\.?))?)\b|(?:यूपीआई\s+)?संदर्भ"


def extract(report):
    text = unicodedata.normalize("NFKC", report).lower()
    text = "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)
    references = []
    for match in re.finditer(REFERENCE_LABEL, text):
        match_ids = re.match(r"[\s:#-]*(\d{12}(?!\d)(?:(?:\s*(?:,|and|और)\s*)\d{12}(?!\d))*)", text[match.end():])
        if match_ids:
            references.extend(re.findall(r"\d{12}", match_ids[1]))
    amount_match = re.search(
        rf"(?:₹\s*|\brs\.?\s*|\binr\s*){AMOUNT}|(?<![\d,.]){AMOUNT}\s*(?:rupees?\b|rupaye\b|रुपये|रुपए)", text
    )
    amount = int(Decimal((amount_match[1] or amount_match[2]).replace(",", "")) * 100) if amount_match else None
    time_match = re.search(r"(?<!\d)(\d{1,2}):([0-5]\d)(?!\d)(?:\s*(am|pm)\b)?", text)
    time = None
    if time_match:
        hour, minute = int(time_match[1]), int(time_match[2])
        period = time_match[3]
        if period and 1 <= hour <= 12:
            time = f"{hour % 12 + 12 * (period == 'pm'):02d}:{minute:02d}"
        elif not period and hour < 24:
            time = f"{hour:02d}:{minute:02d}"
    return {"references": list(dict.fromkeys(references)), "amount": amount, "time": time}


def minutes(time):
    hour, minute = map(int, time.split(":"))
    return hour * 60 + minute


def evidence(fields, ledger):
    refs, amount, time = fields["references"], fields["amount"], fields["time"]
    if refs:
        matches = [entry for entry in ledger if entry["reference"] in refs]
        conflict = len(matches) != len(refs) or any(
            (amount is not None and entry["amount"] != amount)
            or (time and abs(minutes(entry["time"]) - minutes(time)) > 10)
            for entry in matches
        )
        return matches, "conflict" if conflict else "reference"
    if amount is not None:
        matches = [entry for entry in ledger if entry["amount"] == amount
                   and (not time or abs(minutes(entry["time"]) - minutes(time)) <= 10)]
        return matches, "candidate" if matches else "none"
    return [], "none"


def triage(report, ledger=LEDGER):
    language = classify(report)
    intent = language["intent"]
    fields = extract(report)
    matches, match_type = evidence(fields, ledger)

    if intent == "unknown":
        key = "unknown"
    elif match_type == "conflict":
        key = "conflict"
    elif intent == "refund":
        key = "refund"
    elif match_type != "reference":
        key = "ambiguous"
    elif intent == "duplicate" or len(matches) > 1:
        duplicate = len(matches) == 2 and matches[0]["amount"] == matches[1]["amount"] and all(
            entry["status"] == "Received" for entry in matches
        )
        key = "duplicate" if duplicate else "conflict"
    else:
        key = matches[0]["status"].lower()

    title, guidance, action = DECISIONS[key]
    return {"intent": intent, "intent_label": INTENTS[intent], "model_score": language["score"],
            "fields": fields, "matches": matches, "match_type": match_type, "outcome": key,
            "title": title, "guidance": guidance, "action": action}
