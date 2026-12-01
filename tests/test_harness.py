"""Unit and integration tests for PhysVerify-PLE."""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile
from typing import Any

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import harness  # noqa: E402
import taskbridge  # noqa: E402


def test_submission_yaml_validates_with_official_ple_spec() -> None:
  """Verifies submission.yaml passes Google's official kit.spec.validate()."""
  ple_root = ROOT.parent / "ple-main"
  if not ple_root.exists():
    pytest.skip("ple-main repo not adjacent")
  sys.path.insert(0, str(ple_root))
  import yaml
  from kit import spec

  raw = (ROOT / "submission.yaml").read_text(encoding="utf-8")
  data = yaml.safe_load(raw)
  problems = spec.validate(data)
  assert problems == [], f"submission.yaml validation errors: {problems}"
  parsed = spec.parse(raw)
  assert parsed.name == "physverify-ple"
  assert parsed.model.api == "google-cloud/gemini-4-hydrogen"


def test_smart_clip_preserves_traceback() -> None:
  body = "ok line\n" * 500
  tb = "Traceback (most recent call last):\n  File 'calc.py', line 9\nValueError: negative shear"
  clipped = harness.smart_clip(body + tb, limit=500)
  assert "ValueError: negative shear" in clipped
  assert "Traceback (most recent call last):" in clipped
  assert "characters omitted" in clipped


def test_parse_arguments_rejects_nan_and_non_dict() -> None:
  bad_nan = {"arguments": '{"x": NaN}'}
  err = harness.parse_arguments(bad_nan)
  assert isinstance(err, str) and "error:" in err
  assert bad_nan["arguments"] == "{}"

  bad_list = {"arguments": "[1, 2, 3]"}
  err2 = harness.parse_arguments(bad_list)
  assert isinstance(err2, str) and "error:" in err2
  assert bad_list["arguments"] == "{}"

  good = {"arguments": '{"path": "/app/out.txt"}'}
  parsed = harness.parse_arguments(good)
  assert parsed == {"path": "/app/out.txt"}


def test_loop_guard_detects_repeats_and_consecutive_failures() -> None:
  guard = harness.LoopGuard(threshold=3)
  args = {"command": "false"}
  r1 = guard.observe("bash", args, "exit code 1\nboom")
  assert "[HARNESS DIAGNOSTIC]" not in r1
  r2 = guard.observe("bash", args, "exit code 1\nboom")
  assert "[HARNESS DIAGNOSTIC]" not in r2
  r3 = guard.observe("bash", args, "exit code 1\nboom")
  assert "[HARNESS DIAGNOSTIC]" in r3
  assert "identical arguments 3 times" in r3
  assert "3 consecutive tool calls failed" in r3


def test_marked_adds_claude_cache_breakpoints_without_mutating() -> None:
  msgs = [
      {"role": "system", "content": "sys"},
      {"role": "user", "content": "task"},
      {"role": "assistant", "content": "working"},
  ]
  out = harness.marked(msgs, cache_mark=True)
  assert isinstance(msgs[0]["content"], str)  # original untouched
  assert out[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
  assert out[-1]["content"][0]["cache_control"] == {"type": "ephemeral"}
  assert harness.marked(msgs, cache_mark=False) is msgs


def test_thinking_blocks_and_signed_filter() -> None:
  blocks = harness.thinking_blocks([], [{"type": "thinking", "thinking": "step 1 "}])
  blocks = harness.thinking_blocks(
      blocks, [{"type": "thinking", "thinking": "step 2", "signature": "sig123"}]
  )
  blocks = harness.thinking_blocks(blocks, [{"type": "thinking", "thinking": "unsigned"}])
  assert len(blocks) == 2
  msg = {"role": "assistant", "content": "done", "thinking_blocks": blocks}
  filtered = harness.drop_thinking(msg, unless=harness.signed)
  assert len(filtered["thinking_blocks"]) == 1
  assert filtered["thinking_blocks"][0]["signature"] == "sig123"


def test_format_gate_script_catches_defects_and_passes_clean_files() -> None:
  with tempfile.TemporaryDirectory() as tmp:
    base = pathlib.Path(tmp)
    # 1. Baseline snapshot before files exist
    snap = subprocess.run(
        [sys.executable, "-c", harness.SNAPSHOT_SCRIPT],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=True,
    )
    baseline_json = snap.stdout.strip()

    # 2. Create a mix of valid and defective deliverables
    (base / "empty.txt").write_bytes(b"")
    (base / "bad.py").write_text("def broken(:\n  pass\n", encoding="utf-8")
    (base / "good.py").write_text("x = 1 + 2\n", encoding="utf-8")
    (base / "bad.ifc").write_text("NOT AN IFC FILE", encoding="utf-8")
    (base / "good.ifc").write_text("ISO-10303-21;\nHEADER;\nENDSEC;\n", encoding="utf-8")
    (base / "bad.pdf").write_bytes(b"NOTPDF")
    (base / "good.pdf").write_bytes(b"%PDF-1.7\n%%EOF\n")
    with zipfile.ZipFile(base / "good.zip", "w") as zf:
      zf.writestr("report.md", "# OK\n")
    (base / "bad.zip").write_bytes(b"corrupt zip bytes")

    res = subprocess.run(
        [sys.executable, "-c", harness.FORMAT_GATE_SCRIPT],
        input=baseline_json,
        cwd=tmp,
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(res.stdout)
    assert report["changed_total"] == 9
    defects = "\n".join(report["critical_defects"])
    assert "0-byte file" in defects and "empty.txt" in defects
    assert "Python syntax error" in defects and "bad.py" in defects
    assert "IFC missing ISO-10303-21" in defects and "bad.ifc" in defects
    assert "Invalid PDF header" in defects and "bad.pdf" in defects
    assert "Invalid ZIP" in defects and "bad.zip" in defects

    notes = "\n".join(report["notes"])
    assert "PY syntax OK" in notes and "good.py" in notes
    assert "IFC header OK" in notes and "good.ifc" in notes
    assert "PDF OK" in notes and "good.pdf" in notes
    assert "ZIP OK" in notes and "good.zip" in notes


class _FakeSession:
  """In-memory mock of taskbridge.Session for async end-to-end harness tests."""

  def __init__(self, instruction: str, workdir: str = "/app"):
    self.instruction = instruction
    self.workdir = workdir
    self.limits: dict[str, Any] = {"agent_timeout_sec": 3600}
    self.mcp_servers: list[dict[str, Any]] = []
    self.final_message = ""
    self.files: dict[str, bytes] = {}
    self.logs: list[str] = []
    self.usages: list[tuple[str, int, int, int]] = []
    self.exec_calls: list[str] = []

  def time_left(self) -> float:
    return 3500.0

  async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]:
    self.exec_calls.append(command)
    if "SNAPSHOT_SCRIPT" in command or "st_mtime_ns" in command:
      if "FORMAT_GATE_SCRIPT" in command or "critical_defects" in command:
        return {
            "exit_code": 0,
            "output": json.dumps({
                "changed_files": [{"path": "/app/hello.txt", "bytes": 6}],
                "changed_total": 1,
                "critical_defects": [],
                "notes": [],
            }),
        }
      return {"exit_code": 0, "output": "{}"}
    if "PREFLIGHT" in command or "LIBS:" in command:
      return {"exit_code": 0, "output": "CWD: /app\nPYTHON: 3.12\nLIBS: numpy"}
    return {"exit_code": 0, "output": "ok\n"}

  async def read_file(self, path: str) -> bytes:
    if path not in self.files:
      raise taskbridge.TaskError(f"not found: {path}")
    return self.files[path]

  async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int:
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    if append and path in self.files:
      self.files[path] += raw
    else:
      self.files[path] = raw
    return len(self.files[path])

  async def log(self, text: str) -> None:
    self.logs.append(text)

  async def usage(
      self, model: str, inp: int = 0, out: int = 0, cached: int = 0
  ) -> None:
    self.usages.append((model, inp, out, cached))


def test_agent_smoke_workflow_end_to_end() -> None:
  """Verifies worker tool call + final message + usage accounting."""

  async def _run() -> None:
    session = _FakeSession(
        "Create /app/hello.txt containing HELLO and reply done."
    )
    agent = harness.PhysVerifyAgent(
        session=session,  # type: ignore[arg-type]
        client=object(),  # type: ignore[arg-type]
        model="gemini-4-hydrogen",
    )

    turns = [
        # Turn 1: call write_file
        _make_reply(
            calls={
                0: {
                    "id": "call_1",
                    "name": "write_file",
                    "arguments": json.dumps({"path": "hello.txt", "content": "HELLO\n"}),
                    "extra": {},
                    "function_extra": {},
                }
            },
            finish="tool_calls",
        ),
        # Turn 2: reply done
        _make_reply(text="done", finish="stop"),
    ]

    async def fake_stream(*args: Any, **kwargs: Any) -> harness.Reply:
      return turns.pop(0)

    agent.stream = fake_stream  # type: ignore[method-assign]
    result = await agent.run()
    assert result == "done"
    assert session.files["/app/hello.txt"] == b"HELLO\n"
    assert len(session.usages) == 2

  asyncio.run(_run())


def test_verifier_gap_triggers_targeted_repair_round() -> None:
  """Verifies adversarial verifier catches a gap and triggers a worker fix."""

  async def _run() -> None:
    long_instruction = (
        "Design a structural diaphragm calculation package and save "
        "/app/output/calc.py with verified shear capacity checks. " * 15
    )
    session = _FakeSession(long_instruction)
    agent = harness.PhysVerifyAgent(
        session=session,  # type: ignore[arg-type]
        client=object(),  # type: ignore[arg-type]
        model="gemini-4-hydrogen",
    )
    agent.enable_verifier = True
    agent.max_fix_rounds = 2

    turns = [
        # Worker initial summary
        _make_reply(text="Initial draft written to /app/output/calc.py.", finish="stop"),
        # Verifier finds a critical gap
        _make_reply(text="1. [CRITICAL] Missing seismic R-factor check in calc.py.", finish="stop"),
        # Worker repairs and returns updated summary
        _make_reply(text="Fixed R-factor check in /app/output/calc.py; all assertions pass.", finish="stop"),
        # Verifier passes on round 2
        _make_reply(text="PASS", finish="stop"),
    ]

    async def fake_stream(*args: Any, **kwargs: Any) -> harness.Reply:
      return turns.pop(0)

    agent.stream = fake_stream  # type: ignore[method-assign]
    result = await agent.run()
    assert "Fixed R-factor check" in result
    assert turns == []

  asyncio.run(_run())


def test_format_gate_fast_path_skips_verifier_on_critical_defect() -> None:
  """Verifies 0-token format gate routes broken deliverables directly to worker."""

  async def _run() -> None:
    long_instruction = "Generate /app/output/report.xlsx with zero formula errors. " * 15
    session = _FakeSession(long_instruction)
    agent = harness.PhysVerifyAgent(
        session=session,  # type: ignore[arg-type]
        client=object(),  # type: ignore[arg-type]
        model="gemini-4-hydrogen",
    )
    agent.enable_verifier = True
    agent.max_fix_rounds = 2

    gate_calls = [
        {
            "changed_files": [{"path": "/app/output/report.xlsx", "bytes": 1024}],
            "changed_total": 1,
            "critical_defects": ["Excel formula error(s) in /app/output/report.xlsx: Sheet1!B4=#REF!"],
            "notes": [],
        },
        {
            "changed_files": [{"path": "/app/output/report.xlsx", "bytes": 1024}],
            "changed_total": 1,
            "critical_defects": [],
            "notes": ["XLSX OK"],
        },
    ]

    async def fake_gate() -> dict[str, Any]:
      return gate_calls.pop(0)

    turns = [
        _make_reply(text="Draft report.xlsx created.", finish="stop"),
        # Fast-path worker repair (no verifier call in round 1!)
        _make_reply(text="Fixed #REF! in Sheet1!B4; report.xlsx verified clean.", finish="stop"),
        # Round 2 verifier passes
        _make_reply(text="PASS", finish="stop"),
    ]

    async def fake_stream(*args: Any, **kwargs: Any) -> harness.Reply:
      return turns.pop(0)

    agent.run_format_gate = fake_gate  # type: ignore[method-assign]
    agent.stream = fake_stream  # type: ignore[method-assign]
    result = await agent.run()
    assert "Fixed #REF!" in result
    assert turns == []
    assert gate_calls == []

  asyncio.run(_run())


def test_b64_py_cmd_and_expected_deliverables() -> None:
  """Verifies base64-encoded probes execute cleanly without bash newline bugs."""
  cmd = harness.PhysVerifyAgent._b64_py_cmd("import json\nprint(json.dumps({'ok': 1}))\n")
  # Extract the inner -c argument and run it with current Python interpreter
  inner = cmd.split('python3 -c "', 1)[1].rstrip('"')
  res = subprocess.run([sys.executable, "-c", inner], capture_output=True, text=True, check=True)
  assert json.loads(res.stdout) == {"ok": 1}

  paths = harness.PhysVerifyAgent.extract_expected_deliverables(
      "Read /filesystem/x/task.md and write `/filesystem/x/output/submission.zip` and `/app/files/p/submission/model.ifc`."
  )
  assert paths == [
      "/filesystem/x/output/submission.zip",
      "/app/files/p/submission/model.ifc",
  ]


def test_drop_effort_handles_non_thinking_models() -> None:
  session = _FakeSession("test")
  agent = harness.PhysVerifyAgent(
      session=session,  # type: ignore[arg-type]
      client=object(),  # type: ignore[arg-type]
      model="llama3.1:8b",
  )
  assert agent.effort == {"reasoning_effort": "high"}
  assert agent.drop_effort('"llama3.1:8b" does not support thinking') is True
  assert agent.effort == {}
  assert agent.drop_effort('"llama3.1:8b" does not support thinking') is False


def test_websocket_protocol_round_trip() -> None:
  """Verifies taskbridge WebSocket server handles task -> exec -> done."""
  import websockets.asyncio.client as ws_client

  async def handler(session: taskbridge.Session) -> str:
    res = await session.exec("echo hi")
    return f"completed:{res['output'].strip()}"

  async def _run() -> None:
    server = asyncio.create_task(taskbridge.serve_forever(handler, port=18765))
    await asyncio.sleep(0.2)
    try:
      async with ws_client.connect("ws://127.0.0.1:18765") as ws:
        await ws.send(json.dumps({
            "type": "task",
            "instruction": "Say hi",
            "workdir": "/app",
            "limits": {"agent_timeout_sec": 60},
            "mcp_servers": [],
        }))
        req = json.loads(await ws.recv())
        assert req["type"] == "exec" and req["command"] == "echo hi"
        await ws.send(json.dumps({
            "type": "result",
            "id": req["id"],
            "ok": True,
            "exit_code": 0,
            "output": "hi\n",
            "truncated": False,
            "timed_out": False,
        }))
        done = json.loads(await ws.recv())
        assert done["type"] == "done"
        assert done["final_message"] == "completed:hi"
    finally:
      server.cancel()
      with pytest.raises(asyncio.CancelledError):
        await server

  asyncio.run(_run())


def _make_reply(
    text: str = "",
    calls: dict[int, dict[str, Any]] | None = None,
    finish: str = "stop",
) -> harness.Reply:
  r = harness.Reply()
  r.text = text
  r.calls = calls or {}
  r.finish = finish
  r.usage = type(
      "U",
      (),
      {
          "prompt_tokens": 120,
          "completion_tokens": 25,
          "prompt_tokens_details": type("D", (), {"cached_tokens": 50})(),
      },
  )()
  return r
