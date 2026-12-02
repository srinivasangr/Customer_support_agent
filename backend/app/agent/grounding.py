"""A second model checks the final answer against what the tools returned in this conversation."""

import json
import re

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from app.agent.llm import text_of
from app.agent.prompts import grounding_prompt


def evidence_for(messages: list[BaseMessage], customer: dict, today: str) -> list[str]:
    """What the agent could see: the customer, today's date, what the customer wrote, every tool result, and
    messages support staff wrote to the customer."""
    facts = [f'Customer: {customer["name"]}, membership {customer["membership_tier"]}. Today is {today}.']
    for m in messages:
        if m.type == "human":
            facts.append(f"The customer wrote: {text_of(m.content)}")
        elif m.type == "tool":
            facts.append(f"Tool {m.name} returned: {text_of(m.content)}")
        elif m.type == "ai" and text_of(m.content).startswith("Support specialist "):
            facts.append(text_of(m.content))
    return facts


async def check_grounding(model: BaseChatModel, answer: str, evidence: list[str],
                          config: RunnableConfig) -> dict:
    """Returns {"grounded": True | False | None, "unsupported": [...]}. None means the check could not run."""
    numbered = "\n\n".join(f"[{i}] {fact}" for i, fact in enumerate(evidence, 1))
    request = f"<evidence>\n{numbered}\n</evidence>\n<reply>\n{answer}\n</reply>"
    judge_config = {"callbacks": config.get("callbacks"), "metadata": config.get("metadata"), "tags": ["judge"]}
    try:
        result = await model.ainvoke([SystemMessage(grounding_prompt()), HumanMessage(request)], judge_config)
        verdict = json.loads(re.search(r"\{.*\}", text_of(result.content), re.S).group(0))
        return {"grounded": bool(verdict.get("grounded")), "unsupported": list(verdict.get("unsupported", []))}
    except Exception:
        return {"grounded": None, "unsupported": []}
