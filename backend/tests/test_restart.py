"""Exercise real checkpointer files across independent Python processes."""
import subprocess
import sys
import tempfile
import unittest

SCRIPT = """
import asyncio, sys, platformdirs
from pathlib import Path
from sqlalchemy import create_engine
from unittest.mock import patch
from langchain_core.language_models.fake_chat_models import FakeListChatModel
import syfu.core.db as db

root = Path(sys.argv[1])
platformdirs.user_cache_dir = lambda app: str(root)
platformdirs.user_cache_path = lambda app: root
db.db = create_engine(f"sqlite:///{root}/test.db")
from syfu import memory
from syfu.agents import agent

async def main():
    memory.initialize()
    pid = 'restart-test'
    with patch.object(agent,'get_llm', return_value=FakeListChatModel(responses=['remembered'])):
        if sys.argv[2]=='write':
            assert await agent.run_agent('Neptune',pid)=='remembered'
        else:
            async with agent.persistent_agent(pid) as graph:
                state = await graph.aget_state(agent._config(pid))
                assert state.values['messages'][0].content=='Neptune'
            events = [e async for e in agent.stream_agent('repeat',pid)]
            assert events[-1]['type']=='done'
            assert ''.join(e['text'] for e in events if e['type']=='token')=='remembered', events
asyncio.run(main())
"""


class RestartTests(unittest.TestCase):
    def test_restart_and_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            for mode in ("write", "read"):
                subprocess.run([sys.executable, "-B", "-c", SCRIPT, temp, mode],
                               check=True, timeout=180)
