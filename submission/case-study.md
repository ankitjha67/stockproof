# Countercheck · Panel case study

## Customer and problem

Start with Kiranas and quick-service counters with recurring UPI exceptions and a shared QR, Soundbox, or checkout. A customer shows a debit or success screen while the cashier checks the Soundbox and searches merchant transaction history. Paytm’s existing support guidance already recommends checking merchant history and the customer’s app when a receipt is missing. We have not observed merchants directly. The pilot tests how often a cashier gets stuck and whether Countercheck improves their next action. [Paytm’s receipt verification guide](https://paytm.com/support/paytm-soundbox/how-merchants-can-verify-payment-receipts)

## Product and differentiation

Countercheck takes the cashier’s description in English, Hindi, or Hinglish and routes it to the relevant UPI workflow. Paytm already offers payment verification and a multilingual AI Soundbox, and its consumer app can surface relevant transactions from a support query. Position Countercheck as a merchant-side workflow for unresolved counter cases. Its proposed addition is to show competing ledger entries, withhold receipt confirmation until there is an exact match, and preserve a reviewable handoff. Validate overlap with existing merchant capabilities during discovery. [Paytm AI Soundbox announcement](https://paytm.com/document/ir/press-release/AI-SB.pdf#page=2) · [Paytm consumer UPI support](https://paytm.com/support/upi/how-to-raise-upi-complaint-paytm)

The language model assigns a support intent from free text. Without its output the prototype abstains, even if a reference exists. Deterministic matching controls which ledger rows can support a confirmation. A time or amount match produces a candidate, and a duplicate requires two distinct successful entries of the same amount for review against the bill. A missing or conflicting reference, pending record, failure, refund, or out-of-scope report stays in human review. The prototype uses a local classifier and a synthetic ledger. Its result quality on production reports is unmeasured.

## Market and capture

In September 2026 Paytm reported 1.64 crore merchant subscriptions including devices. Use this installed base as a distribution anchor. If 5% fit the target profile, the initial addressable base is roughly 8.2 lakh merchant subscriptions. Capturing 1–3% of that segment would mean 8,200–24,600 activated merchant locations over 12–24 months. The 5%, 1–3%, and approximate subscription-to-location proxy are planning assumptions. Validate unique locations and recurring exception incidence using internal data before underwriting rollout. [Paytm Q2 FY27 operating KPIs](https://paytm.com/document/ir/financial-results/fy2026-27/Earnings-Presentation_Q2-FY-2027_INR_Paytm.pdf#page=18)

## Why Paytm and business case

Paytm for Business already has merchant transaction history, Soundbox distribution and a merchant support queue. It can test the flow in an existing surface using only the signed-in merchant’s authorized read-only records. Bundle the workflow into existing merchant subscriptions initially. At 20,000 active locations, if each generates two relevant assisted contacts per month and the workflow avoids 30% at an incremental support cost of ₹35 per contact, the illustrative support benefit is ₹50.4 lakh per year before operating costs. Baseline contact rates, cost per contact, and measured deflection require validation. Treat merchant retention and payment share as follow-on measures. [Paytm merchant support channel](https://business.paytmpayments.com/contact-us)

## Regulatory, data and partner route

Use Paytm’s merchant-support workflow and approved read-only acquiring ledger access. Route unsettled disputes through the established merchant or payer app and authorized PSP or bank as appropriate. Confirm the participating acquiring entity, permitted fields, ledger freshness rules, and retention with Paytm Payments, its relevant partner, and legal and privacy teams before a live pilot. The proposed workflow requires no new payment execution or credit underwriting. The prototype does not establish a licensing conclusion. For the pilot, use a clear purpose notice, approved access controls, minimal transaction fields, a defined retention and deletion schedule, and consent for any recording or user-research collection where required. Keep secrets and unnecessary personal details outside support prompts. [RBI payment aggregator directions](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12896) · [NPCI UPI Help](https://www.npci.org.in/uploads/UPI_Help_Brand_Guidelines_86c8c28922.pdf#page=2) · [MeitY privacy rules](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025686cadad39.pdf)

## First pilot

Run for 45 days with 120 merchants in two comparable clusters and randomized assignment at the merchant level. Balance the groups by device type. Both groups retain access to the current merchant app, support channels, and AI Soundbox features where installed. After baseline measurement, show Countercheck to half the stores for eligible UPI receipt exceptions. An independent support reviewer audits the action against the reference, status, and actual payment record. Count every eligible observed case in the denominator, including fallbacks and timeouts. Plan for at least 240 adjudicated total cases and treat a lower count as inconclusive.

**Primary metric.** The share of eligible cases with a correct next action within 60 seconds from the first customer report. Continue only if treatment improves the share by at least **20 percentage points** versus control. Pause on any false assertion that a transaction was received and examine subgroup performance for Hindi and Hinglish reports. Collect contact deflection and recourse as diagnostics. Repeat the pilot if uncertainty is too wide to distinguish the target from noise.

**Resources.** One product lead, one engineer, one merchant-ops lead, two part-time support reviewers, a Paytm acquiring-ledger owner, and a privacy reviewer. Budget up to ₹2 lakh for prototype integration, merchant onboarding, and review. Begin in shadow mode with masked approved records. Move to cashier-facing prompts after the partner and privacy review.

## Live demo · About one minute

1. Open Countercheck with **Silent Soundbox** selected. Point to the Hinglish report, the verified reference and the received ledger row.
2. Switch to **Ambiguous match**. Show the two ₹420 entries and the request for a reference. Queue the review and show that it appears in the case log.
3. Switch to **Debited, pending** to show Hindi input and why the merchant should wait before retrying. Show **Possible duplicate** and the two successful transfers.
4. Close with the 45-day pilot target and state that the demo runs offline on a synthetic ledger.
