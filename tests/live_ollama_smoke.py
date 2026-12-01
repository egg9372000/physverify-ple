"""Live end-to-end smoke test of PhysVerifyAgent against local Ollama."""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import sys
from typing import Any

import openai

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import harness  # noqa: E402
import taskbridge  # noqa: E402


class LocalMockContainerSession:
  """Simulates a PLE task container in a real temporary directory."""

  def __init__(self, instruction: str, workdir: pathlib.Path):
    self.instruction = instruction
    self.workdir = str(workdir).replace("\\", "/")
    self._root = workdir
    self.limits: dict[str, Any] = {"agent_timeout_sec": 300}
    self.mcp_servers: list[dict[str, Any]] = []
    self.final_message = ""
    self.usages: list[tuple[str, int, int, int]] = []

  def time_left(self) -> float:
    return 280.0

  def _local_path(self, p: str) -> pathlib.Path:
    if p.startswith(self.workdir):
      rel = p[len(self.workdir) :].lstrip("/")
      return self._root / rel
    if p.startswith("/app/"):
      return self._root / p[len("/app/") :]
    return self._root / p.lstrip("/")

  async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]:
    return {"exit_code": 0, "output": "(mock exec)\n"}

  async def read_file(self, path: str) -> bytes:
    fp = self._local_path(path)
    if not fp.exists():
      raise taskbridge.TaskError(f"missing {path}")
    return fp.read_bytes()

  async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int:
    fp = self._local_path(path)
    fp.parent.mkdir(parents=True, exist_ok=True)
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    mode = "ab" if append else "wb"
    with open(fp, mode) as fh:
      fh.write(raw)
    return fp.stat().st_size

  async def log(self, text: str) -> None:
    print(f"[LOG] {text[:160]}")

  async def usage(
      self, model: str, inp: int = 0, out: int = 0, cached: int = 0
  ) -> None:
    self.usages.append((model, inp, out, cached))


async def main() -> None:
  import tempfile

  model = os.environ.get("TEST_MODEL", "qwen3.5:9b")
  base_url = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:11434/v1")
  os.environ["ENABLE_PREFLIGHT"] = "0"
  os.environ["ENABLE_FORMAT_GATE"] = "0"
  os.environ["ENABLE_VERIFIER"] = "0"

  client = openai.AsyncOpenAI(base_url=base_url, api_key="ollama", max_retries=0, timeout=180)
  with tempfile.TemporaryDirectory() as tmp:
    wd = pathlib.Path(tmp)
    session = LocalMockContainerSession(
        "Create a file named `hello.txt` in the current working directory whose "
        "entire content is the single line:\n\nHELLO\n\nWhen the file exists, "
        "reply with the word done and stop.",
        wd,
    )
    agent = harness.PhysVerifyAgent(session=session, client=client, model=model)  # type: ignore[arg-type]
    ans = await agent.run()
    hello = wd / "hello.txt"
    print("FINAL:", repr(ans))
    print("HELLO_EXISTS:", hello.exists(), "CONTENT:", repr(hello.read_text() if hello.exists() else ""))
    print("USAGE_CALLS:", session.usages)
    assert hello.exists() and hello.read_text().strip() == "HELLO"
    print("LIVE_OLLAMA_SMOKE: PASS")


if __name__ == "__main__":
  asyncio.run(main())
