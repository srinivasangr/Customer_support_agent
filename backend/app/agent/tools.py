"""The agent's tools. The signed-in customer comes from the run config, never from the model."""

from typing import Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.agent import chaos
from app.kb.search import search_policies as search_policy_index
from app.store import actions, orders, rules, tickets, wallet
from app.store.common import REFUND_DESTINATIONS, REFUND_TIMING, dollars

RefundTo = Literal["original_payment", "wallet"]


def _who(config: RunnableConfig) -> tuple[str, str]:
    """The signed-in customer and chat. Every account tool starts here, so simulated outages start here too."""
    chaos.check_tool()
    session = config["configurable"]
    return session["customer_id"], session["chat_id"]


def _not_found(order_number: str) -> dict:
    return {"error": "not_found", "message": f"There is no order {order_number} on this account."}


@tool
def list_orders(config: RunnableConfig) -> list[dict]:
    """List the customer's recent orders, newest first, with status, total and items."""
    customer_id, _ = _who(config)
    return orders.list_orders(customer_id)


@tool
def get_order(order_number: str, config: RunnableConfig) -> dict:
    """Get one order: items and their return deadlines, payment, delivery and tracking updates, timeline,
    returns and refunds. order_number looks like SN-2026-5001."""
    customer_id, _ = _who(config)
    order = orders.load_order(customer_id, order_number)
    return orders.describe(order) if order else _not_found(order_number)


@tool
def get_wallet(config: RunnableConfig) -> dict:
    """Get the customer's Shopnest wallet balance and recent wallet activity."""
    customer_id, _ = _who(config)
    return wallet.summary(customer_id)


@tool
def search_policies(query: str) -> dict:
    """Search Shopnest's policies: returns, refunds, cancellations, shipping, payments, wallet, membership,
    damaged items, account and support. Call it before answering any question about the rules."""
    hits = search_policy_index(query)
    if not hits:
        return {"results": [], "note": "No policy covers this question."}
    return {"results": [{"source": h.passage.source, "text": h.passage.text, "similarity": h.similarity,
                         "keyword_score": h.keyword_score} for h in hits]}


@tool
def cancel_order(order_number: str, reason: str, config: RunnableConfig,
                 refund_to: RefundTo = "original_payment") -> dict:
    """Ask to cancel an order that has not shipped. The store's rules are checked here. If the order can be
    cancelled, the customer gets a confirmation card, and nothing changes until they confirm it."""
    customer_id, chat_id = _who(config)
    order = orders.load_order(customer_id, order_number)
    if order is None:
        return _not_found(order_number)
    refusal = rules.cancel_refusal(order)
    if refusal:
        return {"status": "refused", "reason": refusal}

    amount = rules.cancel_refund_cents(order)
    summary = (f"Cancel order {order['order_number']} and refund {dollars(amount)} "
               f"to {REFUND_DESTINATIONS[refund_to]}")
    action = actions.propose(chat_id, customer_id, "cancel_order",
                             {"order_number": order["order_number"], "reason": reason, "refund_to": refund_to},
                             summary, amount)
    return {"status": "needs_confirmation", "action_id": action["id"], "summary": summary,
            "refund_arrives": REFUND_TIMING[refund_to]}


@tool
def request_return(order_number: str, item_name: str, reason: str, config: RunnableConfig,
                   refund_to: RefundTo = "original_payment") -> dict:
    """Ask to return one delivered item. item_name is the product name as shown on the order. The return
    window and rules are checked here. If the item can be returned, the customer gets a confirmation card,
    and nothing changes until they confirm it."""
    customer_id, chat_id = _who(config)
    order = orders.load_order(customer_id, order_number)
    if order is None:
        return _not_found(order_number)
    item = orders.find_item(order, item_name)
    if item is None:
        return {"error": "item_not_found", "items_on_order": [i["name"] for i in order["items"]]}
    refusal = rules.return_refusal(order, item)
    if refusal:
        return {"status": "refused", "reason": refusal}

    amount = rules.item_refund_cents(order, item)
    summary = (f"Return {item['name']} from order {order['order_number']}. Refund of {dollars(amount)} "
               f"to {REFUND_DESTINATIONS[refund_to]} after the item is received")
    action = actions.propose(chat_id, customer_id, "return_item",
                             {"order_number": order["order_number"], "item_id": item["id"],
                              "reason": reason, "refund_to": refund_to},
                             summary, amount)
    return {"status": "needs_confirmation", "action_id": action["id"], "summary": summary,
            "pickup": "scheduled within 2 business days after the customer confirms",
            "refund_arrives": f"after the item reaches our warehouse; then {REFUND_TIMING[refund_to]}"}


@tool
def create_ticket(summary: str, category: Literal["refund", "delivery", "payment", "order", "account", "other"],
                  config: RunnableConfig, order_number: str | None = None,
                  priority: Literal["normal", "high"] = "normal") -> dict:
    """Hand the case to a human specialist. summary: what the customer wants and what was already checked."""
    customer_id, chat_id = _who(config)
    order = orders.load_order(customer_id, order_number) if order_number else None
    return tickets.create(customer_id, chat_id, category, summary,
                          order_id=order["id"] if order else None, priority=priority)


@tool
def get_ticket_status(config: RunnableConfig) -> list[dict]:
    """Get the customer's support tickets: status, whether a person picked them up, and their replies."""
    customer_id, _ = _who(config)
    return tickets.for_customer(customer_id)


TOOLS = [list_orders, get_order, get_wallet, search_policies, cancel_order, request_return,
         create_ticket, get_ticket_status]

# Safe to run twice: they only read, or only propose a change the customer must still confirm.
RETRYABLE = {"list_orders", "get_order", "get_wallet", "search_policies", "cancel_order", "request_return",
             "get_ticket_status"}

STEP_LABELS = {
    "list_orders": "Looking up your orders",
    "get_order": "Checking the order",
    "get_wallet": "Checking your wallet",
    "search_policies": "Searching Shopnest policies",
    "cancel_order": "Checking if the order can be cancelled",
    "request_return": "Checking if the item can be returned",
    "create_ticket": "Passing your case to a specialist",
    "get_ticket_status": "Checking your support tickets",
}
