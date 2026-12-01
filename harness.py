# Copyright 2026 PhysVerify-PLE Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""PhysVerify-PLE: Physics- & Format-Verified Agent Harness for PLEBench.

Architecture highlights:
1. Universal Multi-Model Streaming Client: supports OpenAI Chat Completions,
   Responses API fallback, Claude ephemeral prompt-cache breakpoints and signed
   thinking blocks, Gemini extra_content thought signatures, and adaptive
   recovery for context-window, output-token, and reasoning-effort errors.
2. Zero-Token Pre-Flight Workspace Recon: runs one fast, read-only container
   probe before Turn 1 to inventory files, engineering Python libraries, and
   MCP servers, eliminating wasted exploratory turns.
3. Gate-First Optimize-Second (GFOS) Engineering Protocol: enforces explicit
   hard-constraint ledgers, zero-mental-arithmetic Python verification scripts
   in /tmp/pv_work, early feasible deliverable drafts, and constrained
   objective optimization.
4. Thrash / Loop Guard & Smart Output Compression: preserves tracebacks and
   table headers while detecting repeated identical or failing calls and
   injecting strategy-pivot diagnostics.
5. Zero-Token Deterministic Deliverable Gate + Lean Adversarial Verifier:
   validates created/modified files (.zip, .xlsx formulas, .py syntax, .ifc
   headers/entities, .docx/.pdf integrity, non-zero byte counts) at zero LLM
   cost, then optionally runs a fresh read-only adversarial verifier (with MCP
   access) and up to MAX_FIX_ROUNDS targeted worker repairs.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import posixpath
import re
import sys
import types
from typing import Any

import openai
import taskbridge

# ---------------------------------------------------------------------------
# Configuration (read from environment variables set by submission.yaml / kit)
# ---------------------------------------------------------------------------

MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)

TOOL_RESULT_CHARS = 30_000
DIRECT_MCP_CHARS = 40_000
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 12
FINISH_MARGIN_SEC = 180
VERIFIER_MIN_SEC = 180
FIX_ROUND_MIN_SEC = 180
RETRY_WAITS = (5, 15, 30, 60, 120)
MIN_OUTPUT = 1024
UNREAD_KEEP = 600
CONTEXT_MARGIN = 1024

CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)|extra (inputs|fields)|unexpected",
    re.I,
)

CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})

# ---------------------------------------------------------------------------
# Engineering Prompts (Gate-First Optimize-Second Protocol)
# ---------------------------------------------------------------------------

WORKER_SYSTEM = """You are a licensed principal physical-engineering specialist working in an offline Linux container. Your tools run inside the container: bash (starts in {workdir}), read_file, write_file, and edit_file.{mcp}

Follow the Gate-First Optimize-Second (GFOS) Engineering Protocol strictly:
1. SPEC, TEMPLATES & BATCH INGESTION FIRST: Read the full prompt (and any `task.md`) plus all files in `templates/` first. Instead of reading PDFs/workbooks one-by-one across dozens of turns, write ONE small Python script in `/tmp/pv_work/ingest.py` (using `write_file`) to extract governing parameters, tables, and template sheet/column schemas from all input files into `/tmp/pv_work/notes.md`. That prevents re-reading the same document after context compaction.
2. HARD CONSTRAINTS vs. OBJECTIVES: Separate every HARD CONSTRAINT (safety factors, code limits, clearances, clashes, ampacity, voltage drop, bearing/settlement limits, exact deliverable paths/names/ZIP structure, required MCP actions) from DESIGN OBJECTIVES (cost, LCC, weight, material efficiency). Breaking even one hard constraint caps the score at 0.4.
3. MODULAR CODE, ZERO MENTAL ARITHMETIC: Perform all engineering calculations, unit conversions, geometry/routing, takeoff counts, and cost totals in modular Python scripts under `/tmp/pv_work/` written with `write_file` (never paste multi-hundred-line scripts into bash heredocs; fix bugs with `edit_file` instead of rewriting from scratch). Assert dimensional units, sign conventions, and every hard constraint explicitly in code.
4. TEMPLATE-FIRST FEASIBLE DELIVERABLE EARLY, THEN OPTIMIZE: Populate existing templates (preserving exact sheet names, cell layouts, column headers, and DXF layers) to produce a 100% hard-constraint-compliant (`G = 1`) deliverable at the exact requested path early, verify it end-to-end, and then run parametric/discrete optimization sweeps — committing an improved design ONLY when all hard-constraint assertions pass with margin.
5. REAL FORMATS & CLEAN PACKAGING: Generate genuine `.docx`, `.xlsx`, `.pdf`, `.ifc`, `.dxf`, `.zip` files using installed Python libraries (`pymupdf`, `openpyxl`, `python-docx`, `ezdxf`, `ifcopenshell`, `reportlab`). Verify zero Excel formula errors (`#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A`), valid ZIP members, and runnable `.py` deliverables.
6. TIME BUDGET: You have about {minutes} minutes total; remaining time is appended to tool outputs.

When finished, reply WITHOUT calling a tool: give a crisp, verifiable engineering summary listing every deliverable's exact path, governing code/calculation results, constraint compliance checks, and any MCP actions completed. Your final reply is graded together with your files."""

VERIFIER_SYSTEM = """You are an independent principal engineering QA auditor in an offline Linux container. You have read-only inspection tools (`bash` starting in {workdir}, `read_file`{mcp_note}). DO NOT create, edit, or delete any files or mutate MCP state.

Your job is to catch hard-constraint (`G = 0`) failures, missing deliverables, packaging errors, calculation/unit mistakes, and omitted rubric items:
1. Verify every requested deliverable exists at the EXACT path and format required, is non-empty, and has zero format/formula/archive/syntax defects.
2. Independently recompute the top governing numerical constraints from the source files with Python (`python3 -c ...` without writing files in deliverable folders) — do not blindly trust the worker's summary.
3. For design/optimization tasks, flag any hard-constraint violation as CRITICAL and note any obvious, safe objective improvement.
4. For review/memo/world tasks, verify every stakeholder question, code citation, and required MCP app/ticket state update is complete.

Decision format:
- If all deliverables, calculations, constraints, and required actions hold, reply with the single word `PASS` and nothing else.
- Otherwise, reply with a concise numbered list of concrete, actionable gaps (mark hard-constraint or missing-deliverable issues as `[CRITICAL]`), each specific enough for the engineer to fix immediately."""

MCP_DIRECT = """

The task also provides local MCP tools (functions named `<server>__<tool>`)."""

MCP_CATALOG = """

The task also provides local MCP tools listed below by server. Call `mcp_find` to inspect parameter schemas, then `mcp_call` to invoke them.
{catalog}"""

SUMMARY_PROMPT = """The conversation is approaching the context window limit, so earlier turns will be compacted. Write dense, factual engineering handoff notes so you can continue seamlessly:
1. Exact task requirements, hard constraints, objective, and required deliverable paths.
2. Key input file findings, parsed numbers, units, and MCP IDs/records.
3. Every deliverable or `/tmp/pv_work/` script created/modified so far (exact paths and verification status).
4. Exact remaining steps and open constraint checks."""

# ---------------------------------------------------------------------------
# Read-only container probes (0 LLM tokens, creates ZERO files in container)
# ---------------------------------------------------------------------------

PREFLIGHT_SCRIPT = r"""
import os, sys, importlib.util
roots = []
for p in [os.getcwd(), "/app", "/filesystem"]:
    if p and os.path.isdir(p) and os.path.realpath(p) not in [os.path.realpath(r) for r in roots]:
        roots.append(p)
print("CWD:", os.getcwd())
print("PYTHON:", sys.version.split()[0])
libs = ["numpy", "scipy", "pandas", "openpyxl", "docx", "pymupdf", "pdfplumber", "pypdf", "ifcopenshell", "ezdxf", "matplotlib", "PIL", "cv2", "reportlab", "sympy"]
avail = [m for m in libs if importlib.util.find_spec(m) is not None]
print("LIBS:", ", ".join(avail) if avail else "(stdlib only)")
hints = []
if "pymupdf" in avail:
    hints.append("PDF: import pymupdf; doc=pymupdf.open(p); [pg.get_text() for pg in doc]")
if "ezdxf" in avail:
    hints.append("DXF read: import ezdxf; msp=ezdxf.readfile(p).modelspace(); list(msp); lwpoly.get_points('xy')")
    hints.append("DXF write: doc=ezdxf.new('R2010'); doc.layers.add('L'); msp=doc.modelspace(); msp.add_lwpolyline(pts, close=True, dxfattribs={'layer':'L'}); msp.add_text('T', dxfattribs={'layer':'L','height':1.0}).set_placement((x,y))")
if "openpyxl" in avail:
    hints.append("XLSX: import openpyxl; wb=openpyxl.load_workbook(p, data_only=True)")
if "docx" in avail:
    hints.append("DOCX: import docx; d=docx.Document(p)")
if hints:
    print("API_HINTS:\n  " + "\n  ".join(hints))
lines = []
for root in roots:
    lines.append(f"TREE {root}:")
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__", "node_modules", ".venv", ".cache"))
        rel = os.path.relpath(dirpath, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if depth > 4:
            dirnames[:] = []
            continue
        for fn in sorted(filenames):
            fp = os.path.join(dirpath, fn)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                sz = -1
            lines.append(f"  {fp} ({sz}B)")
            count += 1
            if count >= 100:
                lines.append("  ... (truncated)")
                break
        if count >= 100:
            break
print("\n".join(lines[:160]))
"""

SNAPSHOT_SCRIPT = r"""
import json, os
snap = {}
roots = []
for p in [os.getcwd(), "/app", "/filesystem"]:
    if p and os.path.isdir(p) and os.path.realpath(p) not in [os.path.realpath(r) for r in roots]:
        roots.append(p)
for root in roots:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "node_modules", ".venv")]
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                st = os.stat(fp)
                snap[fp] = [st.st_size, int(st.st_mtime_ns)]
            except OSError:
                pass
print(json.dumps(snap))
"""

FORMAT_GATE_SCRIPT = r"""
import json, os, py_compile, sys, zipfile
baseline = json.loads(sys.stdin.read() or "{}")
roots = []
for p in [os.getcwd(), "/app", "/filesystem"]:
    if p and os.path.isdir(p) and os.path.realpath(p) not in [os.path.realpath(r) for r in roots]:
        roots.append(p)
changed = []
for root in roots:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "node_modules", ".venv")]
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                st = os.stat(fp)
                cur = [st.st_size, int(st.st_mtime_ns)]
                if baseline.get(fp) != cur:
                    changed.append((fp, st.st_size))
            except OSError:
                pass

changed.sort()
critical = []
notes = []
ERROR_TOKENS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")

for fp, sz in changed:
    ext = os.path.splitext(fp)[1].lower()
    if sz == 0:
        critical.append(f"0-byte file: {fp}")
        continue
    if ext == ".zip":
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                bad = zf.testzip()
                if bad:
                    critical.append(f"Corrupt ZIP member {bad} in {fp}")
                names = zf.namelist()
                if not names:
                    critical.append(f"Empty ZIP archive: {fp}")
                else:
                    notes.append(f"ZIP OK: {fp} ({len(names)} entries: {', '.join(names[:10])})")
        except Exception as exc:
            critical.append(f"Invalid ZIP {fp}: {exc}")
    elif ext == ".py":
        try:
            py_compile.compile(fp, doraise=True)
            notes.append(f"PY syntax OK: {fp} ({sz}B)")
        except Exception as exc:
            critical.append(f"Python syntax error in {fp}: {exc}")
    elif ext == ".xlsx":
        try:
            import openpyxl
            wb = openpyxl.load_workbook(fp, data_only=True)
            errs = []
            for sname in wb.sheetnames:
                ws = wb[sname]
                for row in ws.iter_rows(values_only=False):
                    for cell in row:
                        val = cell.value
                        if isinstance(val, str) and any(tok in val for tok in ERROR_TOKENS):
                            errs.append(f"{sname}!{cell.coordinate}={val}")
                            if len(errs) >= 10:
                                break
                    if len(errs) >= 10:
                        break
            if errs:
                critical.append(f"Excel formula error(s) in {fp}: {', '.join(errs)}")
            else:
                notes.append(f"XLSX OK: {fp} ({len(wb.sheetnames)} sheets, 0 cached errors)")
        except ImportError:
            notes.append(f"XLSX present ({sz}B, openpyxl unavailable for scan): {fp}")
        except Exception as exc:
            critical.append(f"Invalid XLSX {fp}: {exc}")
    elif ext == ".ifc":
        try:
            with open(fp, "rb") as fh:
                head = fh.read(256).decode("latin-1", "replace")
            if "ISO-10303-21" not in head:
                critical.append(f"IFC missing ISO-10303-21 header: {fp}")
            else:
                notes.append(f"IFC header OK: {fp} ({sz}B)")
        except Exception as exc:
            critical.append(f"Unreadable IFC {fp}: {exc}")
    elif ext == ".docx":
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    critical.append(f"Invalid DOCX (missing word/document.xml): {fp}")
                else:
                    notes.append(f"DOCX OK: {fp} ({sz}B)")
        except Exception as exc:
            critical.append(f"Invalid DOCX {fp}: {exc}")
    elif ext == ".pdf":
        try:
            with open(fp, "rb") as fh:
                magic = fh.read(8)
            if not magic.startswith(b"%PDF-"):
                critical.append(f"Invalid PDF header in {fp}")
            else:
                notes.append(f"PDF OK: {fp} ({sz}B)")
        except Exception as exc:
            critical.append(f"Unreadable PDF {fp}: {exc}")

print(json.dumps({
    "changed_files": [{"path": fp, "bytes": sz} for fp, sz in changed[:120]],
    "changed_total": len(changed),
    "critical_defects": critical,
    "notes": notes[:40],
}))
"""

# ---------------------------------------------------------------------------
# Tool Definitions
# ---------------------------------------------------------------------------


def make_tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary."""
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


READ_ONLY_TOOLS = [
    make_tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a fresh shell in workdir; only files"
        " persist.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": "Stop command after this many seconds (default 120).",
        },
    ),
    make_tool(
        "read_file",
        "Read a UTF-8 text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
]

WORKER_TOOLS = READ_ONLY_TOOLS + [
    make_tool(
        "write_file",
        "Create or overwrite a file in the task container (parents created).",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": "Append to end of file instead of overwriting.",
        },
    ),
    make_tool(
        "edit_file",
        "Replace exact text in a file. old_text must match uniquely unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]

MCP_CATALOG_TOOLS = [
    make_tool(
        "mcp_find",
        "Search the task's MCP tools and show descriptions + JSON schemas.",
        ["query"],
        query={
            "type": "string",
            "description": "Tool name or keywords describing what you need.",
        },
    ),
    make_tool(
        "mcp_call",
        "Invoke one of the task's MCP tools by exact catalog name.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "Catalog tool name."},
        arguments={"type": "object"},
    ),
]

# ---------------------------------------------------------------------------
# Helpers: Environment, Smart Clipping, LoopGuard, Streaming & Protocol
# ---------------------------------------------------------------------------


def env_flag(name: str, default: bool = True) -> bool:
  raw = os.environ.get(name)
  if raw is None:
    return default
  return raw.strip().lower() not in ("0", "false", "no", "off", "")


def get_model_name() -> str:
  return os.environ.get("MODEL_NAME", "")


def get_reasoning_effort(model: str) -> str:
  override = os.environ.get("REASONING_EFFORT")
  if override:
    return override
  return "max" if any(m in model.lower() for m in MAX_EFFORT_MODELS) else "high"


def build_client() -> openai.AsyncOpenAI:
  return openai.AsyncOpenAI(
      base_url=os.environ.get("MODEL_BASE_URL") or os.environ.get("OPENAI_BASE_URL"),
      api_key=(
          os.environ.get("MODEL_API_KEY")
          or os.environ.get("OPENAI_API_KEY")
          or "none"
      ),
      max_retries=0,
      timeout=900,
  )


def smart_clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates long output while preserving headers and error tracebacks."""
  if len(text) <= limit:
    return text
  # If a Python traceback or explicit error exists near the tail, reserve extra
  # tail budget so the root cause stays intact.
  has_error = bool(
      re.search(r"Traceback \(most recent call last\)|Error:|Exception:", text[-limit // 2 :])
  )
  head = limit // 2 if has_error else (limit * 2) // 3
  tail = limit - head
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters omitted ...]\n"
      f"{text[-tail:]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses tool call arguments as a strict JSON object and canonicalizes."""

  def reject(constant: str) -> None:
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  """Strips inline <think>...</think> reasoning blocks."""
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def merged(old: Any, new: Any, key: str = "") -> Any:
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def signed(block: Any) -> bool:
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def marked(messages: list[dict[str, Any]], cache_mark: bool) -> list[dict[str, Any]]:
  """Adds Claude ephemeral cache_control breakpoints without mutating history."""
  if not cache_mark or not messages:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      items.append({"role": m["role"], "content": m["content"]})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class LoopGuard:
  """Detects duplicate tool calls and repeated bash failures to curb token waste."""

  def __init__(self, threshold: int = 3):
    self.threshold = max(2, threshold)
    self._call_counts: dict[str, int] = {}
    self._consecutive_failures = 0

  def observe(self, name: str, args: dict[str, Any], result: str) -> str:
    key_raw = json.dumps({"n": name, "a": args}, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha1(key_raw.encode("utf-8", "replace")).hexdigest()
    self._call_counts[digest] = self._call_counts.get(digest, 0) + 1

    failed = result.startswith("error:") or (
        name == "bash" and not result.startswith("exit code 0\n")
    )
    if failed:
      self._consecutive_failures += 1
    else:
      self._consecutive_failures = 0

    warnings = []
    if self._call_counts[digest] >= self.threshold:
      warnings.append(
          f"You invoked `{name}` with identical arguments "
          f"{self._call_counts[digest]} times. Do NOT repeat the same call; "
          "change approach, inspect inputs differently, or move to the next step."
      )
    if self._consecutive_failures >= self.threshold:
      warnings.append(
          f"{self._consecutive_failures} consecutive tool calls failed. Pause, "
          "diagnose the root cause (missing file, wrong path, library error, "
          "or schema mismatch), and test a minimal fix."
      )
    if not warnings:
      return result
    return result + "\n\n[HARNESS DIAGNOSTIC]\n" + "\n".join(f"- {w}" for w in warnings)


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a task MCP server."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="physverify-ple")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra: dict[str, Any] = {}
    self._by_index: dict[int, int] = {}
    self._by_id: dict[str, int] = {}
    self._last: int | None = None

  def add_call(self, part: Any) -> None:
    index = getattr(part, "index", None)
    call_id = getattr(part, "id", None) or ""
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):
  """Raised when retrying a model call would exceed the time reserve."""


class CutOff(asyncio.TimeoutError):
  """Raised when a streamed reply is cut off by its deadline."""


class StreamBadRequest(openai.OpenAIError):
  """Raised when an SSE stream reports a non-retryable bad request."""


class StreamCut(openai.OpenAIError):
  """Raised when an SSE stream terminates without a finish reason."""


def stream_error(error: Any) -> openai.OpenAIError:
  def field(name: str) -> Any:
    return error.get(name) if isinstance(error, dict) else getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


# ---------------------------------------------------------------------------
# PhysVerifyAgent: Streaming Multi-Model Engine + GFOS + Format Gate + Verifier
# ---------------------------------------------------------------------------


class PhysVerifyAgent:
  """Executes a full PLE task with pre-flight recon, format gate, and QA audit."""

  def __init__(
      self,
      session: taskbridge.Session,
      client: openai.AsyncOpenAI | None = None,
      model: str | None = None,
  ):
    self.session = session
    self.client = client or build_client()
    self.model = model if model is not None else get_model_name()
    self.cache_mark = "claude" in self.model.lower()
    self.compact_at_default = int(os.environ.get("COMPACT_AT_TOKENS", "180000"))
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.enable_preflight = env_flag("ENABLE_PREFLIGHT", True)
    self.enable_format_gate = env_flag("ENABLE_FORMAT_GATE", True)
    self.enable_verifier = env_flag("ENABLE_VERIFIER", True)
    self.max_fix_rounds = int(os.environ.get("MAX_FIX_ROUNDS", "2"))
    self.max_worker_turns = int(os.environ.get("MAX_WORKER_TURNS", "0"))
    self.max_verifier_turns = int(os.environ.get("MAX_VERIFIER_TURNS", "12"))
    self.loop_guard = LoopGuard(int(os.environ.get("LOOP_BREAK_THRESHOLD", "3")))

    self.worker_tools: list[dict[str, Any]] = list(WORKER_TOOLS)
    self.verifier_tools: list[dict[str, Any]] = list(READ_ONLY_TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.mcp_prompt = ""
    self.mcp_calls_logged: list[str] = []

    self.context_window: int | None = None
    self.max_output = self.output_ceiling
    self.token_limit = "max_completion_tokens"
    self.effort: dict[str, str] = {"reasoning_effort": get_reasoning_effort(self.model)}
    self.responses = self.model.lower().startswith(RESPONSES_MODELS)
    self.finish_margin = FINISH_MARGIN_SEC

    self.baseline_snapshot = "{}"
    self.worker_turns = 0

  # ---- Container 0-Token Probes -------------------------------------------

  @staticmethod
  def _b64_py_cmd(script: str) -> str:
    """Encodes a multi-line Python probe cleanly so bash never mangles newlines."""
    payload = base64.b64encode(script.encode("utf-8")).decode("ascii")
    return f"python3 -c \"import base64; exec(base64.b64decode('{payload}').decode('utf-8'))\""

  @staticmethod
  def extract_expected_deliverables(instruction: str) -> list[str]:
    """Extracts explicit absolute deliverable file paths mentioned in instruction."""
    found = re.findall(r"(/(?:app|filesystem)/[^\s`\"'<>),;]+)", instruction)
    out: list[str] = []
    for raw in found:
      p = raw.rstrip(".:")
      low = p.lower()
      if any(
          tok in low
          for tok in ("/output/", "/submission/", "submission.zip", "solution.py", "model.ifc")
      ) and os.path.splitext(p)[1]:
        if p not in out:
          out.append(p)
    return out

  async def capture_baseline(self) -> None:
    """Captures read-only file mtime/size snapshot before the worker acts."""
    if not self.enable_format_gate:
      return
    try:
      res = await self.session.exec(
          self._b64_py_cmd(SNAPSHOT_SCRIPT), timeout_sec=15
      )
      if res.get("exit_code") == 0 and res.get("output"):
        raw = res["output"].strip()
        json.loads(raw)  # validate JSON
        self.baseline_snapshot = raw
    except (taskbridge.TaskError, ValueError) as exc:
      await self.session.log(f"baseline snapshot skipped: {exc}")

  async def preflight_recon(self) -> str:
    """Runs one fast read-only container inventory at 0 LLM tokens."""
    if not self.enable_preflight:
      return ""
    try:
      res = await self.session.exec(
          self._b64_py_cmd(PREFLIGHT_SCRIPT), timeout_sec=15
      )
      if res.get("exit_code") == 0 and res.get("output"):
        return smart_clip(res["output"].strip(), 7000)
    except taskbridge.TaskError as exc:
      await self.session.log(f"preflight recon skipped: {exc}")
    return ""

  async def run_format_gate(self) -> dict[str, Any]:
    """Runs read-only deterministic deliverable validation at 0 LLM tokens."""
    empty: dict[str, Any] = {
        "changed_files": [],
        "changed_total": 0,
        "critical_defects": [],
        "notes": [],
    }
    if not self.enable_format_gate:
      return empty
    cmd = (
        f"{self._b64_py_cmd(FORMAT_GATE_SCRIPT)} <<'__PV_SNAP__'\n"
        f"{self.baseline_snapshot}\n__PV_SNAP__"
    )
    try:
      res = await self.session.exec(cmd, timeout_sec=30)
      if res.get("exit_code") == 0 and res.get("output"):
        data = json.loads(res["output"].strip())
        if isinstance(data, dict):
          changed_paths = {item["path"] for item in data.get("changed_files") or []}
          defects = list(data.get("critical_defects") or [])
          for exp in self.extract_expected_deliverables(self.session.instruction):
            if exp not in changed_paths:
              defects.append(f"Expected deliverable not yet created/updated: {exp}")
          if (
              len(self.session.instruction) >= 500
              and data.get("changed_total", 0) == 0
              and not self.mcp_calls_logged
          ):
            defects.append("No deliverable file has been created or modified in /app or /filesystem yet.")
          data["critical_defects"] = defects
          return data
    except (taskbridge.TaskError, ValueError) as exc:
      await self.session.log(f"format gate skipped: {exc}")
    return empty

  def format_gate_summary(self, gate: dict[str, Any]) -> str:
    lines = ["## Deterministic Pre-Submission Audit (0-Token Check)"]
    changed = gate.get("changed_files") or []
    lines.append(
        f"- Created/modified files detected: {gate.get('changed_total', len(changed))}"
    )
    for item in changed[:40]:
      lines.append(f"  - `{item['path']}` ({item['bytes']} bytes)")
    if self.mcp_calls_logged:
      lines.append(
          f"- MCP tool calls invoked ({len(self.mcp_calls_logged)}): "
          + ", ".join(self.mcp_calls_logged[-20:])
      )
    defects = gate.get("critical_defects") or []
    if defects:
      lines.append("- CRITICAL FORMAT DEFECTS:")
      for d in defects:
        lines.append(f"  - [CRITICAL] {d}")
    else:
      lines.append("- Format/syntax/archive/formula checks: 0 critical defects.")
    for note in (gate.get("notes") or [])[:20]:
      lines.append(f"  - {note}")
    return "\n".join(lines)

  # ---- MCP Connection & Discovery -----------------------------------------

  async def connect_mcp(self) -> str:
    for spec in self.session.mcp_servers:
      server = MCPServer(self.session, spec)
      try:
        await server.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {server.name} unavailable: {exc}")
        continue
      for t in server.tools:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
        self.mcp[unique_name(name, self.mcp)] = (server, t)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.worker_tools) + len(functions) <= MAX_TOOLS
    ):
      self.worker_tools += functions
      self.verifier_tools += functions
      return MCP_DIRECT
    self.worker_tools += MCP_CATALOG_TOOLS
    self.verifier_tools += MCP_CATALOG_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item: tuple[str, tuple[MCPServer, dict[str, Any]]]) -> int:
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; check the server/tool names listed in"
          " the system prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  # ---- Main Task Orchestration --------------------------------------------

  async def run(self) -> str:
    self.mcp_prompt = await self.connect_mcp()
    await self.capture_baseline()
    recon = await self.preflight_recon()

    left = self.session.time_left()
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )

    user_prompt = self.session.instruction
    if recon:
      user_prompt += f"\n\n## Pre-Flight Workspace Inventory (Read-Only)\n```\n{recon}\n```"

    worker_messages = [
        {
            "role": "system",
            "content": WORKER_SYSTEM.format(
                workdir=self.session.workdir,
                mcp=self.mcp_prompt,
                minutes=int(left / 60) if left else "unlimited",
            ),
        },
        {"role": "user", "content": user_prompt},
    ]

    # Reserve 20% of long tasks (or at least VERIFIER_MIN_SEC + finish_margin)
    # for the deterministic gate + adversarial verification + targeted repairs.
    is_substantive = len(self.session.instruction) >= 500
    worker_reserve = self.finish_margin
    if self.enable_verifier and is_substantive and left is not None and left > 900:
      worker_reserve = max(self.finish_margin + VERIFIER_MIN_SEC, left * 0.20)

    summary, turns = await self.run_loop(
        messages=worker_messages,
        tools=self.worker_tools,
        reserve=worker_reserve,
        record_final=True,
        allow_writes=True,
        max_turns=self.max_worker_turns,
    )
    self.worker_turns += turns

    # Skip heavy verification on tiny smoke/MCP tasks (e.g., kit check).
    if not is_substantive and self.worker_turns <= 4:
      gate = await self.run_format_gate()
      if not gate.get("critical_defects"):
        return summary or self.session.final_message

    # Deterministic 0-Token Deliverable Format Gate + Adversarial Verifier Loop
    repair_turns = max(10, self.max_worker_turns // 3) if self.max_worker_turns > 0 else 0
    for round_idx in range(self.max_fix_rounds):
      gate = await self.run_format_gate()
      gate_report = self.format_gate_summary(gate)
      await self.session.log(f"format gate round {round_idx + 1}: {gate_report[:800]}")

      rem = self.session.time_left()
      if rem is not None and rem < self.finish_margin + FIX_ROUND_MIN_SEC:
        break

      # Fast-path: if 0-token gate caught critical packaging/formula/syntax or
      # missing-deliverable defects, send straight back to Worker at 0 verifier tokens!
      if gate.get("critical_defects"):
        worker_messages.append({
            "role": "user",
            "content": (
                "An automated pre-submission format audit detected CRITICAL "
                "deliverable defects:\n"
                + "\n".join(f"- {d}" for d in gate["critical_defects"])
                + "\n\nFix every defect immediately (write and package the "
                "required deliverable at its exact path using modular scripts "
                "with write_file/edit_file), re-verify the deliverables, and "
                "reply with your updated final summary."
            ),
        })
        summary, turns = await self.run_loop(
            messages=worker_messages,
            tools=self.worker_tools,
            reserve=self.finish_margin,
            record_final=True,
            allow_writes=True,
            max_turns=repair_turns,
        )
        self.worker_turns += turns
        continue

      if not self.enable_verifier:
        break

      # Fresh read-only Adversarial Verifier pass
      verifier_reserve = (
          self.finish_margin
          if rem is None
          else max(self.finish_margin, rem - min(rem * 0.35, 900))
      )
      mcp_note = ", and read-only MCP inspection tools" if self.mcp else ""
      verifier_messages = [
          {
              "role": "system",
              "content": VERIFIER_SYSTEM.format(
                  workdir=self.session.workdir, mcp_note=mcp_note
              ),
          },
          {
              "role": "user",
              "content": (
                  f"## Original Task\n{self.session.instruction}\n\n"
                  f"{gate_report}\n\n"
                  f"## Engineer's Final Summary\n{summary}"
              ),
          },
      ]
      verdict, _ = await self.run_loop(
          messages=verifier_messages,
          tools=self.verifier_tools,
          reserve=verifier_reserve,
          record_final=False,
          allow_writes=False,
          max_turns=self.max_verifier_turns,
      )
      await self.session.log(f"verifier round {round_idx + 1}: {verdict[:1000]}")
      cleaned = verdict.strip("*_` .!\r\n\t").upper()
      if cleaned == "PASS" or cleaned.startswith("PASS\n"):
        break
      if not cleaned:
        await self.session.log("verifier returned empty verdict; keeping verified deliverables")
        break

      rem_after = self.session.time_left()
      if rem_after is not None and rem_after < self.finish_margin + 90:
        break

      worker_messages.append({
          "role": "user",
          "content": (
              "An independent engineering QA auditor inspected your deliverables "
              f"and identified the following gaps:\n\n{verdict}\n\n"
              "Fix every confirmed gap (prioritizing `[CRITICAL]` hard-constraint "
              "or missing-deliverable items), re-verify with code, and reply with "
              "your updated final summary."
          ),
      })
      summary, turns = await self.run_loop(
          messages=worker_messages,
          tools=self.worker_tools,
          reserve=self.finish_margin,
          record_final=True,
          allow_writes=True,
          max_turns=repair_turns,
      )
      self.worker_turns += turns

    return summary or self.session.final_message

  # ---- Generic Streaming Tool-Calling Loop --------------------------------

  async def run_loop(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      reserve: float,
      record_final: bool,
      allow_writes: bool,
      max_turns: int = 0,
  ) -> tuple[str, int]:
    prompt_tokens = 0
    nudges, head, turns = 0, "", 0
    checkpoint_turn = max(6, int(max_turns * 0.65)) if max_turns > 0 else 0
    while True:
      left = self.session.time_left()
      if left is not None and left < reserve:
        text = await self.finish_step(
            messages, tools, "Time budget for this step is almost up."
        )
        if record_final and text:
          self.session.final_message = text
        return text or (self.session.final_message if record_final else ""), turns
      if max_turns > 0 and turns >= max_turns:
        text = await self.finish_step(
            messages, tools, f"Turn budget ({max_turns} turns) reached for this step."
        )
        if record_final and text:
          self.session.final_message = text
        return text or (self.session.final_message if record_final else ""), turns
      try:
        reply, prompt_tokens = await self.complete(
            messages, tools, prompt_tokens, tool_choice="auto", reserve=reserve, head=head
        )
      except OutOfTime:
        text = await self.finish_step(
            messages, tools, "Time is almost up and the model is not answering."
        )
        if record_final and text:
          self.session.final_message = text
        return text or self.session.final_message, turns
      except CutOff:
        text = await self.finish_step(
            messages, tools, "Time budget for this step was reached."
        )
        if record_final and text:
          self.session.final_message = text
        return text or self.session.final_message, turns

      turns += 1
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        messages.append(reply.message())
      text = visible(head + reply.text)
      if record_final and text:
        self.session.final_message = text

      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          nudges, head = 0, head + reply.text
          messages.append({
              "role": "user",
              "content": (
                  f"Your reply hit the {self.max_output}-token output limit. "
                  "Continue where it stopped, and write long deliverables to "
                  "files rather than inline text."
              ),
          })
          continue
        if visible(reply.text) or nudges >= 2:
          return text or (self.session.final_message if record_final else ""), turns
        nudges += 1
        messages.append({
            "role": "user",
            "content": (
                "Continue the task; when finished, reply with your concise "
                "summary of deliverables and results."
            ),
        })
        continue

      nudges, head = 0, ""
      for call, args in zip(reply.calls.values(), arguments):
        if isinstance(args, dict):
          result = await self.run_tool(
              call["name"], args, allow_writes=allow_writes, reserve=reserve
          )
          result = self.loop_guard.observe(call["name"], args, result)
        else:
          result = args
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; "
              "write large files in parts with append=true."
          )
        messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )

      left = self.session.time_left()
      if left is not None:
        messages[-1]["content"] += f"\n[{int(max(0, left) // 60)} minutes left]"
      if checkpoint_turn and allow_writes and turns == checkpoint_turn:
        messages[-1]["content"] += (
            f"\n[TURN CHECKPOINT {turns}/{max_turns}]: Stop exploratory reading "
            "and ensure your complete, hard-constraint-compliant deliverable is "
            "generated, packaged at the exact required output path, and verified."
        )
      if prompt_tokens > self.compact_at():
        prompt_tokens = await self.compact(
            messages, tools, prompt_tokens, reserve, force=False
        )

  async def finish_step(
      self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], why: str
  ) -> str:
    messages.append({
        "role": "user",
        "content": (
            f"{why} Stop calling tools now and reply with your final summary: "
            "each deliverable's exact path, key verified results, and status."
        ),
    })
    left = self.session.time_left()
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      reply, _ = await self.complete(
          messages, tools, self.estimate_prompt_tokens(messages),
          tool_choice="none", reserve=reserve, head=""
      )
      return visible(reply.text)
    except (CutOff, openai.OpenAIError, OutOfTime):
      return ""

  # ---- Streaming Completion + Error Recovery ------------------------------

  async def complete(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      prompt_tokens: int,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> tuple[Reply, int]:
    reserve = self.finish_margin if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    while True:
      try:
        reply = await self.stream(messages, tools, prompt_tokens, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        prompt_tokens = await self.record_usage(reply, messages)
        return reply, prompt_tokens
      except openai.APIStatusError as exc:
        if exc.status_code == 400:
          ok, prompt_tokens = await self.remedy(
              str(exc), messages, tools, prompt_tokens, reserve
          )
          if ok:
            continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure: Exception = exc
      except StreamBadRequest as exc:
        ok, prompt_tokens = await self.remedy(
            str(exc), messages, tools, prompt_tokens, reserve
        )
        if ok:
          continue
        raise
      except (openai.APIError, StreamCut) as exc:
        failure = exc

      wait = next(waits, None)
      if wait is None:
        raise failure
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        await self.session.log(
            f"model call failed ({str(failure)[:300]}); no time left to wait {wait}s"
        )
        raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"model call failed ({str(failure)[:300]}); retrying in {wait}s"
      )
      await asyncio.sleep(wait)

  async def remedy(
      self,
      error: str,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      prompt_tokens: int,
      reserve: float,
  ) -> tuple[bool, int]:
    if CONTEXT_FULL.search(error):
      sent = self.max_output
      measured, prompt_tokens = self.learn_context(error, prompt_tokens)
      room = self.room(prompt_tokens)
      if measured and room is not None and room >= MIN_OUTPUT and self.output_limit(prompt_tokens) < sent:
        return True, prompt_tokens
      compacted, new_tokens = await self._try_compact_force(
          messages, tools, prompt_tokens, reserve
      )
      if compacted:
        return True, new_tokens
      if not measured and self.output_limit(prompt_tokens) < sent:
        return True, prompt_tokens
      if self.cut_unread(messages, prompt_tokens):
        return True, self.estimate_prompt_tokens(messages)
      return False, prompt_tokens
    changed = (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.shrink_output(error)
    )
    return changed, prompt_tokens

  async def _try_compact_force(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      prompt_tokens: int,
      reserve: float,
  ) -> tuple[bool, int]:
    before = self.estimate_prompt_tokens(messages)
    after = await self.compact(messages, tools, prompt_tokens, reserve, force=True)
    return after < before, after

  def use_responses(self, error: str) -> bool:
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def drop_effort(self, error: str) -> bool:
    if not self.effort or not re.search(
        r"reasoning[._]effort|does not support thinking|thinking.{0,24}not supported",
        error,
        re.I,
    ):
      return False
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed )?"
        r"(?:number of )?(?:output|completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str, prompt_tokens: int) -> tuple[bool, int]:
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window), prompt_tokens

  def room(self, prompt_tokens: int) -> int | None:
    return (
        self.context_window - prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self, prompt_tokens: int) -> int:
    room = self.room(prompt_tokens)
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    if not self.context_window:
      return self.compact_at_default
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(self.compact_at_default, self.context_window - room - CONTEXT_MARGIN),
    )

  @staticmethod
  def estimate_prompt_tokens(messages: list[dict[str, Any]]) -> int:
    return (
        sum(
            len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
            for m in messages
        )
        // 4
    )

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      prompt_tokens: int,
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    left = self.session.time_left()
    self.max_output = self.output_limit(prompt_tokens)
    reply = Reply()

    async def read() -> None:
      if self.responses:
        await self.respond(reply, messages, tools, tool_choice)
        return
      kwargs: dict[str, Any] = {
          "model": self.model,
          "messages": marked(messages, self.cache_mark),
          "tools": tools,
          "tool_choice": tool_choice,
          "stream": True,
          "stream_options": {"include_usage": True},
          **self.effort,
          self.token_limit: self.max_output,
      }
      stream = await self.client.chat.completions.create(**kwargs)
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else max(1.0, left - reserve))
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc

    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(messages)}"
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self,
      reply: Reply,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      tool_choice: str,
  ) -> None:
    effort = self.effort.get("reasoning_effort")
    stream = await self.client.responses.create(
        model=self.model,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False} for t in tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record_usage(
      self, reply: Reply, messages: list[dict[str, Any]]
  ) -> int:
    if reply.usage is None:
      return self.estimate_prompt_tokens(messages)
    await self.report_usage(reply)
    return reply.usage.prompt_tokens or self.estimate_prompt_tokens(messages)

  async def report_usage(self, reply: Reply) -> None:
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        self.model, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  # ---- Tool Dispatch ------------------------------------------------------

  async def run_tool(
      self,
      name: str,
      args: dict[str, Any],
      allow_writes: bool = True,
      reserve: float = FINISH_MARGIN_SEC,
  ) -> str:
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        server, t = self.mcp[name]
        self.mcp_calls_logged.append(name)
        return smart_clip(await server.call(t["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      if not allow_writes and name in ("write_file", "edit_file"):
        return f"error: {name} is disabled in read-only audit mode"
      if name == "bash":
        return smart_clip(await self.bash(**args, reserve=reserve))
      if name == "read_file":
        return smart_clip(await self.read_file(**args))
      if name == "write_file":
        return smart_clip(await self.write_file(**args))
      if name == "edit_file":
        return smart_clip(await self.edit_file(**args))
      return f"error: there is no tool named {name}"
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def resolve_path(self, path: str) -> str:
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(
      self, command: str, timeout_sec: int = 120, reserve: float = FINISH_MARGIN_SEC
  ) -> str:
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - reserve)))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        f"exit code {result['exit_code']}{note}\n"
        f"{result['output'] or '(no output)'}"
    )

  async def read_file(self, path: str) -> str:
    data = await self.session.read_file(self.resolve_path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash "
          "(python3, openpyxl, python-docx, pypdf, unzip -l, ...)"
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    size = await self.session.write_file(
        self.resolve_path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    text = (await self.session.read_file(self.resolve_path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add surrounding "
          "context or set replace_all=true"
      )
    await self.session.write_file(
        self.resolve_path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  # ---- Context Compaction -------------------------------------------------

  @staticmethod
  def unread(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    last = max(
        (n for n, m in enumerate(messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in messages[last:] if m["role"] == "tool"]

  async def compact(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      prompt_tokens: int,
      reserve: float,
      force: bool = False,
  ) -> int:
    unread_ids = {id(m) for m in self.unread(messages)}
    results = [(n, m) for n, m in enumerate(messages) if m["role"] == "tool"]
    cuts, size = [], max(
        self.estimate_prompt_tokens(messages), prompt_tokens if force else 0
    )
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      if len(m["content"]) > 600 and id(m) not in unread_ids:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... compacted to save context; re-run tool if needed ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: compacted {len(cuts)} old tool results")
      est = self.estimate_prompt_tokens(messages)
      if not force or not self.context_window or est <= self.compact_at():
        return est

    cut = len(messages) - 6
    while cut > 3 and messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:
      return self.estimate_prompt_tokens(messages)
    try:
      notes = await self.stream(
          messages[:cut] + [{"role": "user", "content": SUMMARY_PROMPT}],
          tools,
          prompt_tokens,
          "none",
          reserve,
      )
    except (openai.APIError, StreamCut, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"context: summary failed ({str(exc)[:200] or 'timeout'})"
      )
      return self.estimate_prompt_tokens(messages)
    await self.report_usage(notes)
    text = visible(notes.text) if notes.finish is not None else ""
    if not text:
      return self.estimate_prompt_tokens(messages)
    if notes.finish == "length":
      text += "\n[notes reached output limit]"
    messages[:] = (
        messages[:2]
        + [{
            "role": "user",
            "content": (
                "Engineering handoff notes (earlier turns compacted):\n" + text
            ),
        }]
        + messages[cut:]
    )
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    return self.estimate_prompt_tokens(messages)

  def cut_unread(
      self, messages: list[dict[str, Any]], prompt_tokens: int
  ) -> bool:
    unread = [m for m in self.unread(messages) if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens(messages)
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = smart_clip(m["content"], max(UNREAD_KEEP, keep))
    return True


async def solve(session: taskbridge.Session) -> str:
  """Top-level PLE task handler invoked by taskbridge.run()."""
  model = get_model_name()
  print(
      f"physverify-ple: workdir={session.workdir}, model={model}, "
      f"mcp_servers={len(session.mcp_servers)}",
      file=sys.stderr,
      flush=True,
  )
  return await PhysVerifyAgent(session, model=model).run()
