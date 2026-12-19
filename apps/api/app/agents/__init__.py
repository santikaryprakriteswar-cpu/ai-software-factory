"""Software factory: a LangGraph multi-agent system for engineering productivity, DevOps and QA.

supervisor (reason) -> specialists in parallel (act, via MCP tools) -> evaluator (eval)
    -> supervisor again with the evaluator's feedback, until the goal is met or the iteration
       budget is spent -> supervisor writes the final report.
Every LLM call, MCP tool call, agent-to-agent message and evaluation is traced to the database
and shown on the Agent Trace screen.
"""
