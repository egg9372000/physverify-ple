# PhysVerify-PLE — Physics- & Format-Verified Agent Harness

An open-source (Apache 2.0) autonomous engineering agent harness built for **Google – Agent Harness on Physical-Engineering's Last Exam (PLE)**.

## Key Architectural Innovations (`PhysVerify-PLE v1.2`)

1. **Base64-Safe Zero-Token Pre-Flight Workspace Recon**: Runs a single read-only container probe before Turn 1 to map workspace directories, installed engineering Python libraries (`numpy`, `scipy`, `pymupdf`/`fitz`, `ezdxf` read+write APIs, `openpyxl`, `python-docx`, `ifcopenshell`), and MCP servers—saving 3–5 exploratory turns per task without shell-quoting bugs.
2. **Gate-First Optimize-Second (GFOS) Protocol**: Structured around PLE's constrained scoring law (`s = 0.4p + 0.6 G O'`), separating hard safety/code constraints (`G`) from cost/efficiency objectives (`O'`), enforcing zero-mental-arithmetic Python verification in `/tmp/pv_work/`, modular `ingest.py -> notes.md` document extraction, early feasible deliverable drafts, and assertion-gated optimization sweeps.
3. **Thrash `LoopGuard` & Traceback-Preserving `smart_clip`**: Detects repeated identical or failing tool calls to force strategy pivots while preserving Python tracebacks and structural table headers during output compression.
4. **Zero-Token Deterministic Deliverable Format Gate**: Snapshots workspace state pre- vs. post-worker and deterministically audits created/modified deliverables (`.zip` integrity, `.xlsx` formula errors `#REF!`/`#DIV/0!`/`#VALUE!`/`#NAME?`/`#N/A`, `.py` syntax, `.ifc` ISO-10303-21 headers, `.docx`/`.pdf` magic bytes, 0-byte checks) with fast-path repair before spending verifier tokens.
5. **Lean Read-Only Adversarial Verifier**: Independent read-only auditor with bash + MCP access verifies governing hard constraints and returns concise `[CRITICAL]` repair items for up to `MAX_FIX_ROUNDS` (default 2) targeted rounds.
6. **Universal Multi-Model Streaming Engine (`drop_effort` Cross-Family Fix)**: Supports all 11 Google-sponsored `google-cloud/<id>` models (streaming Chat Completions + Responses API fallback, Claude ephemeral cache breakpoints & signed thinking blocks, Gemini `extra_content` thought signatures) plus local OpenAI-compatible open-weight models (`qwen3.5:9b`, `llama3.1:8b`). Configured for Stage 2 with **`google-cloud/gemini-4-hydrogen`** ($1.50/$7.50/$0.075 per 1M In/Out/Cached tokens).

## Local Open-Weight Dev-Set Evaluation & Reproducibility Note

Consistent with Kaggle Staff guidance, our committed `artifacts/` were generated locally at \$0 cost using open-weight **`openai-compatible/qwen3.5:9b`** (with local **`qwen3.5:9b`** judge via an authenticated local gateway) across 25/29 PLE dev tasks (covering all 4 engineering disciplines, all 3 grading regimes, and 8 MCP world tasks, peaking at **0.1473** on `fire-solve-convergence` and **0.1098** on `les-mesh-resolution`), plus cross-family validation on 17/29 non-world tasks using Meta **`openai-compatible/llama3.1:8b`** (peaking at **0.1948** on `landscape-sheet-revision`). Before final commit, `submission.yaml` targets `google-cloud/gemini-4-hydrogen` with full Stage-2 context/turn limits and zero private keys or `.env` files.

## Running Unit Tests

```bash
uv run --with openai==3.26.1 --with websockets==15.0.1 --with pytest pytest tests/test_harness.py
```

## Official PLE Validation (WSL2 / Linux)

```bash
uv run python -m kit validate ../physverify-ple-submit
uv run python -m kit artifacts ../physverify-ple-submit
```
