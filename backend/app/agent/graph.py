from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, trim_messages
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agent import chaos
from app.agent.prompts import system_prompt
from app.agent.tools import RETRYABLE, TOOLS
from app.clock import long_date, now

HISTORY_MESSAGES = 40


async def retry_once(request, execute):
    """A tool that failed and is safe to repeat gets one more try."""
    result = await execute(request)
    if getattr(result, "status", None) == "error" and request.tool_call["name"] in RETRYABLE:
        result = await execute(request)
    return result


def build_graph(model: BaseChatModel, checkpointer=None, fallback: BaseChatModel | None = None):
    """agent -> tools -> agent ... until the model answers without calling a tool.

    If the main model fails (after its own retries), the fallback model answers instead.
    """
    main = RunnableLambda(chaos.check_model, name="model_health") | model.bind_tools(TOOLS)
    model_with_tools = main.with_fallbacks([fallback.bind_tools(TOOLS)]) if fallback else main

    async def agent(state: MessagesState, config: RunnableConfig) -> dict:
        session = config["configurable"]
        system = SystemMessage(system_prompt(today=long_date(now()), name=session["customer_name"],
                                             tier=session["tier"]))
        history = trim_messages(state["messages"], max_tokens=HISTORY_MESSAGES, token_counter=len,
                                start_on="human")
        reply = await model_with_tools.ainvoke([system, *history], config)
        return {"messages": [reply]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(TOOLS, handle_tool_errors=True, awrap_tool_call=retry_once))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=checkpointer)
