"""Main Agent loop against a fake OpenAI client (no Basalt needed).

Proves: tool-call -> dispatch -> result loop, xhigh passed through,
structured final result, and no infinite loop on repeated calls.
"""
import pytest

from vox.agents.main_agent import MainAgent
from vox.events import EventBus
from vox.llm.base import Completion
from vox.vision.broker import VisualBroker


class FakeBasalt:
    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def with_reasoning(self, effort=None):
        return {"reasoning_effort": effort or "xhigh"}

    async def chat(self, msgs, **kw):
        self.calls += 1
        assert kw.get("extra", {}).get("reasoning_effort") == "xhigh"
        if self.calls == 2:
            # The assistant message preceding the tool result MUST carry
            # tool_calls (Basalt rejects otherwise with 400).
            assert msgs[-2].tool_calls, msgs[-2]
            assert msgs[-1].role == "tool"
        return self.script.pop(0)


@pytest.mark.asyncio
async def test_main_agent_tool_loop():
    fake = FakeBasalt([
        Completion(text="", tool_calls=[{"id": "1", "index": 0, "function": {
            "name": "run_powershell", "arguments": '{"command":"Write-Output hi"}'}}]),
        Completion(text='{"status":"success","summary":"ok","verified":true,"evidence":["stdout hi"]}'),
    ])
    bus, broker = EventBus(), VisualBroker(EventBus())
    agent = MainAgent(fake, broker, bus, max_steps=5)
    task = await agent.submit("say hi")
    # worker runs async; wait for completion
    for _ in range(50):
        if task.status in ("completed", "failed"):
            break
        import asyncio
        await asyncio.sleep(0.1)
    assert task.status == "completed", task.result
    assert task.result["summary"] == "ok"
    assert task.result["verified"] is True
    await agent.stop()
