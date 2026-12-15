"""Reference MCP clients. All runtime imports are optional outside the comparison."""
from __future__ import annotations

import base64
from hashlib import sha256
import sys

from .brief import record_result


def transport(trial):
    from fastmcp.client.transports import StdioTransport

    ws = str(trial.workspace)
    return StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", ws],
                          cwd=ws, keep_alive=False)


async def direct(trial):
    """A minimal Python MCP harness. The scripted decision function receives bytes and text."""
    from fastmcp import Client

    trial.model = "Python fixed calls"
    trial.boundary = "MCP client reply"
    async with Client(transport(trial)) as client:
        names = [tool.name for tool in await client.list_tools()]
        images = []
        while True:
            trial.observe(names, images)
            step = trial.next_call()
            if not step:
                return
            name, arguments = step
            reply = await client.call_tool(name, arguments, timeout=120, raise_on_error=False)
            images = [sha256(base64.b64decode(item.data)).hexdigest()
                      for item in reply.content if item.type == "image"]
            record_result(trial, name, [item.text for item in reply.content if item.type == "text"])


def _inspect(trial, messages, names):
    """Inspect the *model request*, after MCP and Pydantic AI have translated the tool return."""
    from pydantic_ai.messages import BinaryContent, ModelRequest, ToolReturnPart

    images = []
    for message in messages:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            content = getattr(part, "content", [])
            items = content if isinstance(content, list) else [content]
            if isinstance(part, ToolReturnPart) and part.tool_name in trial.calls:
                record_result(trial, part.tool_name, items)
            images.extend(sha256(x.data).hexdigest() for x in items if isinstance(x, BinaryContent) and x.is_image)
    trial.observe(names, images)


async def reference(trial, provider=None):
    from pydantic_ai import Agent
    from pydantic_ai.mcp import MCPToolset
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    from pydantic_ai.usage import UsageLimits

    def decide(messages, info):
        _inspect(trial, messages, [tool.name for tool in info.function_tools])
        step = trial.next_call()
        return ModelResponse(parts=[ToolCallPart(*step) if step else TextPart("Finished.")])

    async def bounded(ctx, call, name, args):
        # Never execute model-written source or accept a model-chosen filesystem path.
        if (name, args) not in trial.steps:
            raise ValueError("Only this brief's exact tool arguments are allowed")
        return await call(name, args)

    server = MCPToolset(transport(trial), prefer_tasks=False, process_tool_call=bounded)
    trial.model = provider or "Pydantic AI FunctionModel"
    trial.boundary = "provider adapter input" if provider else "FunctionModel input"
    if provider:
        from pydantic_ai.models import infer_model
        from pydantic_ai.models.wrapper import WrapperModel

        class ObservedModel(WrapperModel):
            async def request(self, messages, model_settings, model_request_parameters):
                _inspect(trial, messages, [tool.name for tool in model_request_parameters.function_tools])
                response = await super().request(messages, model_settings, model_request_parameters)
                trial.calls.extend(part.tool_name for part in response.parts if isinstance(part, ToolCallPart))
                return response

        model = ObservedModel(infer_model(provider))
        permitted = {name for name, _ in trial.steps}
        server = server.filtered(lambda ctx, tool: tool.name in permitted)
    else:
        model = FunctionModel(decide)
    async with Agent(model, toolsets=[server]) as agent:
        await agent.run(trial.brief, usage_limits=UsageLimits(request_limit=8, tool_calls_limit=6))
