# Demo accounts (Shopnest)

> Synthetic data only. These logins are published on purpose. Every account is loaded by the seed, so the same data appears on every hosted demo.
> Demo clock: **2026-12-01 09:00 UTC** (`demo_clock` in `dataset.json`). All "today" logic uses this value in demo mode.

## Logins

| Email | Password | Account | Use it to try |
|---|---|---|---|
| liam.carter@example.com | `Demo-1001!` | Plus member | Return a jacket (delivered 28 Nov, 30-day window open). Cancel the coffee order (already cancelled, refund done) |
| sofia.martinez@example.com | `Demo-1002!` | Standard | Track an order in transit. Check a return in progress (damaged bedsheet) |
| kenji.tanaka@example.com | `Demo-1003!` | Standard | Cancel an order before it ships (UPI payment, not shipped yet) |
| amara.okafor@example.com | `Demo-1004!` | Plus member | Ask for a refund that was already processed (should not refund twice) |
| lukas.becker@example.com | `Demo-1005!` | Standard | Ask for a refund outside the return window (15 days, delivered 18 Oct). Expect an escalation. A ticket is already open |
| chloe.dubois@example.com | `Demo-1006!` | Standard | Order with a failed payment. The order is not confirmed |
| omar.haddad@example.com | `Demo-1007!` | Standard | **Locked account** (too many failed logins). Sign-in must refuse until an operator unlocks it |
| operator@shopnest.example | `Operator-1000!` | Demo operator | Chaos controls and `/metrics` (Q2). Has no orders |

**Support desk (staff side, separate login):**

| Email | Password | Role | Use it to try |
|---|---|---|---|
| alex.morgan@shopnest.example | `Desk-0001!` | Support agent | Open the Desk, pick up ticket T-9001 (Lukas), reply. The reply appears in Lukas's chat. Read any conversation and write to the customer |
| jordan.lee@shopnest.example | `Admin-0002!` | Desk admin | Everything Alex can do, plus: change a customer's daily token limit, reset usage, pause or resume chat, unlock sign-in, delete conversations |

## What each customer's data shows

| Customer | Order | Status | What the agent should say |
|---|---|---|---|
| Liam | SN-2026-5001 | Delivered 28 Nov | Delivered on time. Jacket and laptop sleeve are returnable until 28 Dec |
| Liam | SN-2026-5007 | Cancelled 26 Nov | Cancelled at his request. Refund of $51.84 went to his **Shopnest wallet** on 27 Nov (wallet balance $51.84) |
| Sofia | SN-2026-5002 | In transit | Earbuds at Columbus, OH. Expected 2 Dec |
| Sofia | SN-2026-5008 | Delivered 9 Nov, return pending | Bedsheet return scheduled for pickup (damaged on arrival) |
| Kenji | SN-2026-5003 | Confirmed, not shipped | Can be cancelled, refund goes back to UPI |
| Amara | SN-2026-5004 | Delivered 14 Nov, refunded 20 Nov | Refund of $97.15 already processed. Must not refund again |
| Lukas | SN-2026-5005 | Delivered 18 Oct | Smart watch return window (15 days) closed on 2 Nov. Agent refuses and offers an escalation. Ticket T-9001 is open |
| Chloe | SN-2026-5006 | Payment failed | Payment of $50.89 was declined. Nothing is shipped. Offer to retry payment |

## Money in one line

All amounts are USD. Stored as cents (for example `7775` = $77.75). Totals are subtotal + shipping + tax.
