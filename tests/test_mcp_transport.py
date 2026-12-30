import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[1]
class TransportTests(unittest.TestCase):
    def test_real_mcp_tools_and_fixture_roundtrip(self):
        async def go():
            params=StdioServerParameters(command=sys.executable,args=[str(ROOT/"tests"/"fixture_server.py")],env={**os.environ,"PYTHONPATH":str(ROOT)})
            async with stdio_client(params) as (reader,writer):
                async with ClientSession(reader,writer) as session:
                    await session.initialize()
                    tools=(await session.list_tools()).tools
                    self.assertEqual({t.name for t in tools},{"search_mail","read_mail"})
                    for t in tools:self.assertTrue(t.annotations.readOnlyHint)
                    r=await session.call_tool("search_mail",{"subject":"Room","limit":1})
                    self.assertFalse(r.isError)
                    data=r.structuredContent or json.loads(r.content[0].text)
                    ref=data["messages"][0]["id"]
                    fetched=await session.call_tool("read_mail",{"id":ref})
                    self.assertFalse(fetched.isError)
                    body=fetched.structuredContent or json.loads(fetched.content[0].text)
                    self.assertIn("Fictional test message",body["text"])
                    self.assertTrue(body["untrusted_email_content"])
        asyncio.run(go())
