-- Shopnest customer support: relational schema.
-- Runs on SQLite (local) and PostgreSQL (cloud). Tables are created in dependency order,
-- and no two tables point at each other, so PostgreSQL accepts the file as it is.
-- Conventions:
--   * Primary keys are readable business IDs ('C-1001', 'O-5001'), so demo output is easy to read.
--   * Money is an INTEGER in cents (USD). Never floats.
--   * Timestamps are ISO 8601 UTC text ('2026-11-22T10:15:00Z').
--   * Status columns use CHECK constraints, so bad values are rejected by the database.
--   * JSON is stored as TEXT, so the same file works on both databases.
--   * policy_chunks.embedding is TEXT here; on PostgreSQL the seed turns it into a pgvector column.

-- ================================================================ SEEDED TABLES (constant demo data)

-- ---------------------------------------------------------------- people
CREATE TABLE customers (
    id               TEXT PRIMARY KEY,                       -- 'C-1001'
    name             TEXT NOT NULL,
    email            TEXT NOT NULL UNIQUE,                   -- stored lowercase
    phone            TEXT,
    membership_tier  TEXT NOT NULL CHECK (membership_tier IN ('standard', 'plus')),
    permissions      TEXT NOT NULL DEFAULT '[]',             -- JSON list, e.g. ["demo_operator"]
    password_hash    TEXT NOT NULL,                          -- argon2id hash (AUTH-02)
    failed_logins    INTEGER NOT NULL DEFAULT 0,
    locked_until     TEXT,                                   -- NULL = not locked
    -- Assistant usage controls, set by Desk admins. NULL limit = the default (DAILY_TOKENS_PER_CUSTOMER).
    daily_token_limit INTEGER,
    usage_reset_at   TEXT,                                   -- usage is counted from here when later than midnight
    chat_blocked     INTEGER NOT NULL DEFAULT 0 CHECK (chat_blocked IN (0, 1)),
    created_at       TEXT NOT NULL
);

-- Human support staff who work the Desk. A separate login and a separate screen from customers.
CREATE TABLE staff_users (
    id              TEXT PRIMARY KEY,                        -- 'S-01'
    name            TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('support_agent', 'admin')),   -- admin: limits, blocking, deleting
    created_at      TEXT NOT NULL
);

CREATE TABLE addresses (
    id            TEXT PRIMARY KEY,                          -- 'A-1001'
    customer_id   TEXT NOT NULL REFERENCES customers(id),
    line1         TEXT NOT NULL,
    city          TEXT NOT NULL,
    state         TEXT NOT NULL,
    postal_code   TEXT NOT NULL,
    country       TEXT NOT NULL DEFAULT 'US',
    is_default    INTEGER NOT NULL DEFAULT 1 CHECK (is_default IN (0, 1))
);

-- ---------------------------------------------------------------- catalogue
CREATE TABLE products (
    id                   TEXT PRIMARY KEY,                   -- 'P-101'
    sku                  TEXT NOT NULL UNIQUE,
    name                 TEXT NOT NULL,
    category             TEXT NOT NULL,
    unit_price_cents     INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    is_returnable        INTEGER NOT NULL CHECK (is_returnable IN (0, 1)),
    return_window_days   INTEGER NOT NULL DEFAULT 0 CHECK (return_window_days >= 0)
);

-- ---------------------------------------------------------------- orders
CREATE TABLE orders (
    id                        TEXT PRIMARY KEY,              -- 'O-5001'
    order_number              TEXT NOT NULL UNIQUE,          -- shown to the customer
    customer_id               TEXT NOT NULL REFERENCES customers(id),
    shipping_address_id       TEXT NOT NULL REFERENCES addresses(id),
    shipping_method           TEXT NOT NULL DEFAULT 'standard' CHECK (shipping_method IN ('standard', 'express')),
    status                    TEXT NOT NULL CHECK (status IN
                                 ('payment_failed', 'confirmed', 'in_transit', 'delivered', 'cancelled')),
    placed_at                 TEXT NOT NULL,
    subtotal_cents            INTEGER NOT NULL CHECK (subtotal_cents >= 0),
    shipping_cents            INTEGER NOT NULL DEFAULT 0 CHECK (shipping_cents >= 0),
    tax_cents                 INTEGER NOT NULL DEFAULT 0 CHECK (tax_cents >= 0),
    total_cents               INTEGER NOT NULL CHECK (total_cents >= 0),
    currency                  TEXT NOT NULL DEFAULT 'USD',
    estimated_delivery_date   TEXT                           -- NULL if not applicable
);

CREATE TABLE order_items (
    id                 TEXT PRIMARY KEY,                     -- 'OI-5001-1'
    order_id           TEXT NOT NULL REFERENCES orders(id),
    product_id         TEXT NOT NULL REFERENCES products(id),
    quantity           INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents   INTEGER NOT NULL CHECK (unit_price_cents >= 0),  -- price at time of purchase
    line_total_cents   INTEGER NOT NULL CHECK (line_total_cents >= 0),
    status             TEXT NOT NULL CHECK (status IN ('active', 'cancelled', 'returned'))
);

-- Status history of an order, one row per change. Answers "when did it ship?" and draws a timeline.
CREATE TABLE order_events (
    id            TEXT PRIMARY KEY,                          -- 'OE-5001-1'
    order_id      TEXT NOT NULL REFERENCES orders(id),
    status        TEXT NOT NULL CHECK (status IN
                     ('placed', 'payment_failed', 'confirmed', 'shipped', 'delivered', 'cancelled')),
    occurred_at   TEXT NOT NULL,
    note          TEXT
);

-- ---------------------------------------------------------------- payments
CREATE TABLE payments (
    id             TEXT PRIMARY KEY,                         -- 'PAY-5001'
    order_id       TEXT NOT NULL REFERENCES orders(id),
    method         TEXT NOT NULL CHECK (method IN ('card', 'upi')),
    status         TEXT NOT NULL CHECK (status IN ('captured', 'failed', 'refunded', 'partially_refunded')),
    amount_cents   INTEGER NOT NULL CHECK (amount_cents >= 0),
    currency       TEXT NOT NULL DEFAULT 'USD',
    provider_ref   TEXT NOT NULL,                            -- masked, e.g. 'ch_****5001'
    created_at     TEXT NOT NULL
);

-- ---------------------------------------------------------------- shipping
CREATE TABLE shipments (
    id                       TEXT PRIMARY KEY,               -- 'SH-5001'
    order_id                 TEXT NOT NULL REFERENCES orders(id),
    carrier                  TEXT NOT NULL,
    tracking_number          TEXT NOT NULL UNIQUE,
    status                   TEXT NOT NULL CHECK (status IN
                                ('label_created', 'in_transit', 'out_for_delivery', 'delivered')),
    shipped_at               TEXT,
    delivered_at             TEXT,
    expected_delivery_date   TEXT
);

-- One row per tracking update. "Where is my order?" reads these, newest first.
CREATE TABLE shipment_events (
    id            TEXT PRIMARY KEY,                          -- 'SE-5001-1'
    shipment_id   TEXT NOT NULL REFERENCES shipments(id),
    status        TEXT NOT NULL CHECK (status IN
                     ('label_created', 'picked_up', 'in_transit', 'out_for_delivery', 'delivered', 'exception')),
    location      TEXT NOT NULL,
    description   TEXT NOT NULL,
    occurred_at   TEXT NOT NULL
);

-- ---------------------------------------------------------------- cancellations, returns, refunds
CREATE TABLE cancellations (
    id             TEXT PRIMARY KEY,                         -- 'CN-3001'
    order_id       TEXT NOT NULL REFERENCES orders(id),
    requested_at   TEXT NOT NULL,
    reason         TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('requested', 'approved', 'rejected', 'completed'))
);

CREATE TABLE returns (
    id              TEXT PRIMARY KEY,                        -- 'RT-2001'
    order_item_id   TEXT NOT NULL REFERENCES order_items(id),
    requested_at    TEXT NOT NULL,
    reason          TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN
                       ('requested', 'pickup_scheduled', 'received', 'refunded', 'rejected')),
    refund_destination  TEXT NOT NULL DEFAULT 'original_payment'
                           CHECK (refund_destination IN ('original_payment', 'wallet'))
);

-- A refund points at what caused it (a cancellation or a return), and where the money went.
CREATE TABLE refunds (
    id                 TEXT PRIMARY KEY,                     -- 'R-2001'
    payment_id         TEXT NOT NULL REFERENCES payments(id),
    order_id           TEXT NOT NULL REFERENCES orders(id),
    cancellation_id    TEXT REFERENCES cancellations(id),
    return_id          TEXT REFERENCES returns(id),
    amount_cents       INTEGER NOT NULL CHECK (amount_cents > 0),
    destination        TEXT NOT NULL DEFAULT 'original_payment'
                          CHECK (destination IN ('original_payment', 'wallet')),
    status             TEXT NOT NULL CHECK (status IN ('pending', 'processed', 'failed')),
    created_at         TEXT NOT NULL,
    processed_at       TEXT,
    CHECK (cancellation_id IS NOT NULL OR return_id IS NOT NULL)
);

-- Ledger of money moving on the card or UPI: captures, failed captures, refunds to the original payment.
CREATE TABLE transactions (
    id             TEXT PRIMARY KEY,                         -- 'TX-5001'
    payment_id     TEXT NOT NULL REFERENCES payments(id),
    order_id       TEXT NOT NULL REFERENCES orders(id),
    type           TEXT NOT NULL CHECK (type IN ('capture', 'capture_failed', 'refund')),
    amount_cents   INTEGER NOT NULL CHECK (amount_cents >= 0),
    status         TEXT NOT NULL CHECK (status IN ('succeeded', 'failed')),
    created_at     TEXT NOT NULL,
    refund_id      TEXT REFERENCES refunds(id)               -- set only for type = 'refund'
);

-- ---------------------------------------------------------------- wallet (store credit)
-- A refund with destination = 'wallet' adds a credit here, instead of a 'refund' row in transactions.
CREATE TABLE wallets (
    customer_id     TEXT PRIMARY KEY REFERENCES customers(id),
    balance_cents   INTEGER NOT NULL DEFAULT 0 CHECK (balance_cents >= 0),  -- always = sum of its transactions
    currency        TEXT NOT NULL DEFAULT 'USD',
    updated_at      TEXT NOT NULL
);

CREATE TABLE wallet_transactions (
    id             TEXT PRIMARY KEY,                         -- 'WT-1001'
    customer_id    TEXT NOT NULL REFERENCES wallets(customer_id),
    type           TEXT NOT NULL CHECK (type IN ('credit', 'debit')),
    amount_cents   INTEGER NOT NULL CHECK (amount_cents > 0),
    refund_id      TEXT REFERENCES refunds(id),              -- set when the credit comes from a refund
    order_id       TEXT REFERENCES orders(id),
    description    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

-- ---------------------------------------------------------------- knowledge base
-- One row per policy section, with its embedding. Built from data/policies by the seed.
CREATE TABLE policy_chunks (
    id             TEXT PRIMARY KEY,                         -- 'returns#return-window'
    doc_id         TEXT NOT NULL,
    title          TEXT NOT NULL,
    section        TEXT NOT NULL,
    text           TEXT NOT NULL,
    content_hash   TEXT NOT NULL,
    embedding      TEXT NOT NULL
);

-- ================================================================ RUNTIME TABLES (start empty, filled by the app)

-- One conversation. The sidebar lists these. Its id is also LangGraph's thread_id.
CREATE TABLE chats (
    id            TEXT PRIMARY KEY,                          -- UUID
    customer_id   TEXT NOT NULL REFERENCES customers(id),    -- the owner; nobody else can read it
    title         TEXT NOT NULL DEFAULT 'New chat',
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended')),
    busy_until    TEXT,                                      -- a reply is being written until then (one at a time)
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

-- A signed-in browser. The cookie holds a random token; only its hash is stored.
CREATE TABLE auth_sessions (
    token_hash    TEXT PRIMARY KEY,
    user_type     TEXT NOT NULL CHECK (user_type IN ('customer', 'staff')),
    user_id       TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL
);

-- An action the agent proposed and the customer must confirm (cancel an order, return an item).
CREATE TABLE pending_actions (
    id             TEXT PRIMARY KEY,                         -- 'PA-...'
    chat_id        TEXT NOT NULL REFERENCES chats(id),
    customer_id    TEXT NOT NULL REFERENCES customers(id),
    kind           TEXT NOT NULL CHECK (kind IN ('cancel_order', 'return_item')),
    params         TEXT NOT NULL,                            -- JSON
    summary        TEXT NOT NULL,                            -- what the confirmation card shows
    amount_cents   INTEGER NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'cancelled', 'expired')),
    created_at     TEXT NOT NULL,
    expires_at     TEXT NOT NULL
);

-- What happened inside one turn, for the Observability drawer. One row per turn.
CREATE TABLE traces (
    id              TEXT PRIMARY KEY,                        -- trace_id (UUID)
    chat_id         TEXT NOT NULL REFERENCES chats(id),
    turn_no         INTEGER NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('done', 'cancelled', 'failed', 'interrupted', 'escalated')),
    prompt_version  TEXT NOT NULL,                           -- e.g. 'agent_v1'
    started_at      TEXT NOT NULL,
    total_ms        INTEGER,
    first_token_ms  INTEGER,
    tokens_in       INTEGER NOT NULL DEFAULT 0,
    tokens_out      INTEGER NOT NULL DEFAULT 0,
    cost_micros     INTEGER NOT NULL DEFAULT 0,              -- millionths of a dollar
    spans           TEXT NOT NULL DEFAULT '[]',              -- JSON [{name, kind, start_ms, dur_ms, status}]  -> Turn tab timeline
    llm_calls       TEXT NOT NULL DEFAULT '[]',              -- JSON [{role, model, messages_sent, tools_offered, response,
                                                             --        tokens_in, tokens_out, first_token_ms, ms, cost_micros}] -> Prompts tab
    tool_calls      TEXT NOT NULL DEFAULT '[]',              -- JSON [{tool, args_masked, result, ms, error}]
    verdicts        TEXT NOT NULL DEFAULT '{}',              -- JSON {scope, grounding, escalation}
    langfuse_trace_id  TEXT                                  -- the same turn in Langfuse, when it is enabled
);

-- One message as the customer sees it in the chat window.
-- The agent's working memory (tool calls, tool results, state between steps) is NOT here:
-- LangGraph's checkpointer keeps that in its own tables, keyed by chats.id.
CREATE TABLE messages (
    id            TEXT PRIMARY KEY,                          -- UUID
    chat_id       TEXT NOT NULL REFERENCES chats(id),
    turn_no       INTEGER NOT NULL,                          -- 1, 2, 3 ... one per question-and-answer
    role          TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'staff')),
    modality      TEXT NOT NULL DEFAULT 'chat' CHECK (modality IN ('chat', 'voice')),
    content       TEXT NOT NULL,                             -- masked: no passwords, no full card numbers
    interrupted   INTEGER NOT NULL DEFAULT 0 CHECK (interrupted IN (0, 1)),
    citations     TEXT NOT NULL DEFAULT '[]',                -- JSON [{doc_id, section, text}]
    trace_id      TEXT REFERENCES traces(id),
    created_at    TEXT NOT NULL
);

-- ================================================================ SUPPORT DESK (seeded ticket + runtime)

-- A case handed from the AI agent to a person (escalation).
CREATE TABLE support_tickets (
    id                  TEXT PRIMARY KEY,                    -- 'T-9001'
    customer_id         TEXT NOT NULL REFERENCES customers(id),
    order_id            TEXT REFERENCES orders(id),
    chat_id             TEXT REFERENCES chats(id),           -- the conversation it came from (NULL for seeded tickets)
    category            TEXT NOT NULL,                       -- 'refund', 'delivery', 'account', ...
    priority            TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high')),
    status              TEXT NOT NULL CHECK (status IN ('open', 'in_progress', 'closed')),
    assignee_staff_id   TEXT REFERENCES staff_users(id),     -- NULL = nobody has picked it up
    channel             TEXT NOT NULL DEFAULT 'chat' CHECK (channel IN ('chat', 'voice')),
    summary             TEXT NOT NULL,                       -- written by the agent for the person
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

-- Everything that happens on a ticket, in order. The Desk shows all of it.
-- public = 1: the customer sees it in their chat (a reply). public = 0: internal note, staff only.
CREATE TABLE ticket_activity (
    id            TEXT PRIMARY KEY,                          -- 'TA-9001-1'
    ticket_id     TEXT NOT NULL REFERENCES support_tickets(id),
    kind          TEXT NOT NULL CHECK (kind IN ('created', 'assigned', 'status', 'note', 'reply', 'refund')),
    author_type   TEXT NOT NULL CHECK (author_type IN ('agent', 'staff', 'customer')),
    author_id     TEXT,                                      -- staff_users.id or customers.id; NULL for the AI agent
    public        INTEGER NOT NULL DEFAULT 0 CHECK (public IN (0, 1)),
    body          TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

-- ================================================================ INDEXES (the lookups done most)
CREATE INDEX idx_addresses_customer     ON addresses(customer_id);
CREATE INDEX idx_orders_customer        ON orders(customer_id, placed_at);
CREATE INDEX idx_order_items_order      ON order_items(order_id);
CREATE INDEX idx_order_events_order     ON order_events(order_id, occurred_at);
CREATE INDEX idx_payments_order         ON payments(order_id);
CREATE INDEX idx_transactions_payment   ON transactions(payment_id);
CREATE INDEX idx_shipments_order        ON shipments(order_id);
CREATE INDEX idx_shipment_events_ship   ON shipment_events(shipment_id, occurred_at);
CREATE INDEX idx_cancellations_order    ON cancellations(order_id);
CREATE INDEX idx_returns_item           ON returns(order_item_id);
CREATE INDEX idx_refunds_payment        ON refunds(payment_id);
CREATE INDEX idx_wallet_tx_customer     ON wallet_transactions(customer_id, created_at);
CREATE INDEX idx_chats_customer         ON chats(customer_id, updated_at);
CREATE INDEX idx_messages_chat          ON messages(chat_id, turn_no);
CREATE INDEX idx_traces_chat            ON traces(chat_id, turn_no);
CREATE INDEX idx_tickets_customer       ON support_tickets(customer_id);
CREATE INDEX idx_tickets_assignee       ON support_tickets(assignee_staff_id, status);
CREATE INDEX idx_ticket_activity_ticket ON ticket_activity(ticket_id, created_at);

-- Not here, on purpose:
--   * LangGraph checkpoint tables: created by the LangGraph library itself (its setup step).
--   * Rate-limit counters and audit log: added when those steps are built.

-- Every change a staff member makes from the Desk console (limits, blocks, deleted chats, messages sent).
CREATE TABLE staff_audit (
    id          TEXT PRIMARY KEY,                            -- 'AU-...'
    staff_id    TEXT NOT NULL REFERENCES staff_users(id),
    action      TEXT NOT NULL,                               -- e.g. 'set_token_limit', 'delete_chat'
    target      TEXT NOT NULL,                               -- customer or chat id
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

-- Demo failure switches (operator only). In the database, so every server instance sees the same switches.
CREATE TABLE chaos_switches (
    name     TEXT PRIMARY KEY,
    enabled  INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1))
);

