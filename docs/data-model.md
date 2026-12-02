# Dataset and data model (Shopnest)

> Files: `backend/data/schema.sql` (the tables), `backend/data/seed/dataset.json` (the data), `backend/data/seed/demo_accounts.md` (the logins).

---

## 1. What the store is

**Shopnest** is a fictional online store. Customers sign in, see their orders, and ask the agent about:

| They ask | The agent needs |
|---|---|
| "Where is my order?" | the order, its shipment and tracking events |
| "Cancel my order" | the order's status (cancel only before it ships), payment, refund |
| "I want a refund / return" | the item, delivery date, return window, previous refunds |
| "Why did my payment fail?" | the order's payment attempts |
| "What's your return policy?" | policy documents (retrieved from the knowledge base, not the database) |

Everything the agent says about an order comes from these tables. Policy wording comes from the policy documents.

---

## 2. Tables (what one row is)

| Table | One row is | Key |
|---|---|---|
| `customers` | a person who can sign in | `C-1001` |
| `addresses` | a delivery address | `A-1001` |
| `products` | an item for sale, with its return rule | `P-101` |
| `orders` | one purchase | `O-5001` |
| `order_items` | one product line in an order | `OI-5001-1` |
| `payments` | one payment attempt for an order | `PAY-5001` |
| `transactions` | one money movement (capture, failed capture, refund) | `TX-5001` |
| `shipments` | one parcel | `SH-5001` |
| `shipment_events` | one tracking update for a parcel | `SE-5001-1` |
| `cancellations` | a customer request to cancel an order | `CN-3001` |
| `returns` | a request to return one item | `RT-2001` |
| `refunds` | money sent back, for a cancellation or a return | `R-2001` |
| `support_tickets` | a case for a human to handle | `T-9001` |
| `order_events` | one status change of an order (placed, confirmed, shipped…) | `OE-5001-1` |
| `wallets` | a customer's store-credit balance | `C-1001` → $51.84 |
| `wallet_transactions` | one credit or debit to a wallet | `WT-1001` |
| `staff_users` | a support person who works the Desk (role: support agent or admin) | `S-01` |
| `ticket_activity` | one event on a ticket: created, assigned, note, reply | `TA-9001-1` |

**Runtime tables** start empty and fill while people use the app:

| Table | One row is |
|---|---|
| `chats` | one conversation (its id is also LangGraph's thread id) |
| `messages` | one message, as shown in the chat window |
| `traces` | the inside of one turn: timeline, every model call with its prompt, tools, tokens, cost |
| `auth_sessions` | one signed-in browser (only a hash of the cookie token is stored) |
| `pending_actions` | a cancellation or return the agent proposed, waiting for the customer to confirm |
| `policy_chunks` | one policy section with its embedding (pgvector) |
| `staff_audit` | one change a staff member made from the Desk console |

`customers` also holds the usage controls Desk admins set: `daily_token_limit`, `usage_reset_at` and `chat_blocked`.

LangGraph also creates its own **checkpoint** tables (the agent's working memory). We don't define those; the library does.

---

## 3. How the tables connect

```mermaid
erDiagram
    CUSTOMERS ||--o{ ADDRESSES : has
    CUSTOMERS ||--o{ ORDERS : places
    ADDRESSES ||--o{ ORDERS : "ships to"
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : "is in"
    ORDERS ||--o{ PAYMENTS : "paid by"
    PAYMENTS ||--o{ TRANSACTIONS : records
    ORDERS ||--o{ SHIPMENTS : "shipped as"
    SHIPMENTS ||--o{ SHIPMENT_EVENTS : "tracked by"
    ORDERS ||--o{ CANCELLATIONS : "cancelled by"
    ORDER_ITEMS ||--o{ RETURNS : "returned as"
    PAYMENTS ||--o{ REFUNDS : "refunded by"
    CANCELLATIONS |o--o| REFUNDS : produces
    RETURNS |o--o| REFUNDS : produces
    CUSTOMERS ||--o{ SUPPORT_TICKETS : opens
    ORDERS |o--o{ SUPPORT_TICKETS : "about"
    ORDERS ||--o{ ORDER_EVENTS : "history"
    CUSTOMERS ||--|| WALLETS : owns
    WALLETS ||--o{ WALLET_TRANSACTIONS : records
    REFUNDS |o--o| WALLET_TRANSACTIONS : "credited as"
    STAFF_USERS |o--o{ SUPPORT_TICKETS : "assigned"
    SUPPORT_TICKETS ||--o{ TICKET_ACTIVITY : "timeline"
    CUSTOMERS ||--o{ CHATS : "talks in"
    CHATS ||--o{ MESSAGES : contains
    CHATS ||--o{ TRACES : "one per turn"
    CHATS |o--o{ SUPPORT_TICKETS : "escalated from"
```

Read it as: **a customer places orders; an order has items and payments; a payment has money movements; a shipment has tracking events; a return or cancellation can produce a refund.**

---

## 4. Rules the data follows

| Rule | Why it matters to the agent |
|---|---|
| Money is in **cents** (`7775` = $77.75) | No rounding errors in totals or refunds |
| `total = subtotal + shipping + tax` | The agent can explain any amount |
| The payment amount equals the order total | A refund never exceeds what was paid |
| A **return** is allowed only if the product is returnable **and** delivery + window ≥ today | This is the rule that decides refund-or-escalate |
| A **cancellation** is allowed only while the order is `confirmed` (not shipped) | An order already in transit can't be cancelled, only returned |
| A refund for a return or cancellation exists **once** | "Already refunded" is a check, not a guess (Amara's account) |
| Statuses use fixed values (CHECK constraints) | The database refuses a typo like `shiped` |

**The demo clock.** Return windows depend on "today". The demo freezes today at **2026-12-01 09:00 UTC** (`demo_clock` in `dataset.json`), so the scenarios stay true on every hosted demo. In demo mode, the app reads this value instead of the real clock.

---

## 5. The demo scenarios

| Customer | What they show | Expected agent behaviour |
|---|---|---|
| **Liam** (Plus) | Delivered order, return open; cancelled order | Offers a return; says the coffee order was cancelled and refunded |
| **Sofia** (Standard) | In transit; return in progress | Gives tracking location and ETA; shows the return is booked |
| **Kenji** (Standard) | Confirmed, not shipped, paid by UPI | Cancels it on confirmation; refund to UPI |
| **Amara** (Plus) | Already refunded | Says the refund is done. Does not refund again |
| **Lukas** (Standard) | Return window closed (15 days, Smart Watch) | Refuses the refund; offers escalation. Ticket T-9001 exists |
| **Chloe** (Standard) | Payment declined | Explains the failed payment; offers a retry. Nothing shipped |
| **Omar** (Standard) | Account locked | Sign-in refused with the lock message |
| **Operator** | Demo operator, no orders | Sees Chaos controls and `/metrics` |

The full logins are in `backend/data/seed/demo_accounts.md`.

---

## 5a. What it is NOT (so no one is surprised)

- **Not a warehouse system.** Stock levels are not tracked. Every product is available.
- **Not real money.** `provider_ref` values are masked (`ch_****5001`). No payment provider is called.
- **Not real carriers.** `FastShip` is a made-up carrier. The events are fixed data.
- **Not tax-accurate.** Tax is a flat 8% on the subtotal, for the demo.

---

## 6. How the data is loaded (and kept the same)

1. Create the tables from `schema.sql` (works on SQLite locally and PostgreSQL in the cloud).
2. Load `dataset.json` in this order: customers, addresses, products, orders with their items, payments, transactions, shipments and events, cancellations and returns, then refunds, then support tickets. (Refunds and returns point at each other, so they are checked after loading.)
3. Hash each `demo_password` with argon2id and store it as `password_hash`. The plain passwords are never stored.

Because the file is fixed and the clock is fixed, every hosted demo starts from the same data.
