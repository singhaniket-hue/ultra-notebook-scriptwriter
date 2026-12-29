#!/usr/bin/env python3
"""
Ultra Notebook YouTube Documentary Pipeline (`run_script_pipeline.py`)

End-to-end Deep-Research-first Standard YouTube Documentary Scriptwriting Workflow
over `/ultra-notebook` (Google NotebookLM, $0 API token cost, `paid_api_fallback: DISABLED`).

Supports the 3-phase human-in-the-loop workflow (for AI agents like Antigravity, Claude,
ChatGPT / Codex, Cursor, OR interactive terminal runs):

  Phase A (`--propose-topics`)      : Accepts a raw title, rough context, or YouTube URL(s),
                                      grounds in NotebookLM, and returns 3 distinct `TOPIC`
                                      options so the user can pick 1-3 or describe their own.
  Phase B (`--generate-input-only`) : Takes the chosen `TOPIC`, user-requested `NUM_RESEARCH_QUERIES`,
                                      and optional `YOUR_TOUCH` points/instructions (or default theme
                                      if skipped), generates `yt-script-input.txt` with `TOPIC`,
                                      `YOUR_TOUCH`, `RESEARCH_QUERIES`, and `SECTION_TITLES`, and stops
                                      so the user can review/approve or request changes BEFORE Deep Research.
  Phase C (`--input-file ...`)      : Executes NotebookLM Deep Research (`--mode deep`) across all
                                      approved `RESEARCH_QUERIES`, runs the verbatim `standard` (v2)
                                      7-phase analysis, Studio Study Guide/Briefing Doc/Mind Map,
                                      outline, section-by-section English script + 6-part production
                                      notes, YouTube SEO metadata, and Romanized Hinglish translation.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from editions import (
    PRODUCTION_CUES_PROMPT_TEMPLATE,
    build_propose_topics_prompt,
    build_topic_ideation_prompt,
    clean_your_touch,
    get_edition_spec,
    normalize_style_name,
)
from ultra_notebook_bridge import BridgeError, UltraNotebookBridge, _parse_json_from_output


def parse_legacy_input_file(path: Path) -> dict[str, list[str]]:
    """Parses `[SECTION]` header config files (`yt-script-input.txt`)."""
    result: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[(.+)\]$", line)
        if m:
            current = m.group(1).strip().upper()
            result.setdefault(current, [])
            continue
        if current is not None:
            result[current].append(line)
    return result


def write_input_config_snapshot(
    path: Path,
    topic: str,
    target_minutes: int,
    sources: list[str],
    num_queries: int,
    queries: list[str],
    titles: list[str],
    your_touch: str,
    artifacts_flag: str,
    audio_flag: str,
    hinglish_flag: str,
    notebook_id: str | None = None,
) -> None:
    touch_clean = clean_your_touch(your_touch)
    lines = [
        "# ============================================================",
        "# Ultra Notebook Scriptwriter - Input Configuration File",
        f"# Topic: {topic}",
        "# Generator Style: standard (Full Research-Based Documentary v2)",
        "# ============================================================",
        "",
    ]
    if notebook_id:
        lines.extend(["[NOTEBOOK_ID]", notebook_id, ""])
    lines.extend(
        [
            "[STYLE]",
            "standard",
            "",
            "[TARGET_MINUTES]",
            str(target_minutes),
            "",
            "[TOPIC]",
            topic,
            "",
            "[YOUR_TOUCH]",
        ]
    )
    if touch_clean:
        lines.extend(touch_clean.splitlines())
    else:
        lines.append("# (Default theme - skipped)")

    lines.extend(["", "[SOURCES]"])
    lines.extend(sources if sources else ["# (None)"])
    lines.extend(
        [
            "",
            "[NUM_RESEARCH_QUERIES]",
            str(num_queries),
            "",
            "[RESEARCH_QUERIES]",
        ]
    )
    lines.extend(queries if queries else ["# (None)"])
    lines.extend(
        [
            "",
            "[NUM_SECTIONS]",
            str(len(titles) if titles else 5),
            "",
            "[SECTION_TITLES]",
        ]
    )
    lines.extend(titles if titles else ["# (AI decides from outline)"])
    lines.extend(
        [
            "",
            "[GENERATE_ARTIFACTS]",
            artifacts_flag,
            "",
            "[GENERATE_AUDIO]",
            audio_flag,
            "",
            "[GENERATE_HINGLISH]",
            hinglish_flag,
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def parse_bool_or_list(val: str | bool | list[str] | None, default_list: list[str]) -> list[str]:
    if val is None:
        return []
    if isinstance(val, bool):
        return list(default_list) if val else []
    if isinstance(val, list):
        if len(val) == 1:
            return parse_bool_or_list(val[0], default_list)
        return [x.strip().lower().replace("-", "_") for x in val if x.strip()]
    s = str(val).strip().lower()
    if s in {"yes", "true", "1", "all"}:
        return list(default_list)
    if s in {"no", "false", "0", "skip", "none", ""}:
        return []
    return [x.strip().lower().replace("-", "_") for x in s.split(",") if x.strip()]


def parse_yes_no(val: str | bool | list[str] | None, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, list):
        return parse_yes_no(val[0] if val else None, default=default)
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in {"yes", "true", "1", "y"}:
        return True
    if s in {"no", "false", "0", "skip", "n"}:
        return False
    return default


def sanitize_slug(title: str, max_len: int = 50) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", title)
    cleaned = re.sub(r"\s+", "-", cleaned.strip())
    return cleaned[:max_len].strip("-") or "script-run"


def strip_chat_tail(text: str) -> str:
    """Removes trailing conversational assistant follow-up offers from script sections."""
    lines = text.strip().splitlines()
    while lines:
        tail = lines[-1].strip()
        if not tail or tail == "---":
            lines.pop()
            continue
        if re.search(
            r"(Want me to write|Ready to move into|Would you like me to|Shall I write|Let me know if you want)",
            tail,
            re.IGNORECASE,
        ):
            lines.pop()
            continue
        break
    return "\n".join(lines).strip()


class PipelineState:
    def __init__(self, state_path: Path):
        self.path = state_path
        self.data: dict[str, Any] = {
            "notebook_id": None,
            "topic": None,
            "draft_prepared": False,
            "ideation_done": False,
            "ideated_queries": [],
            "ideated_titles": [],
            "your_touch_seeded": False,
            "reused_existing_notebook": False,
            "all_research_done": False,
            "seeded_sources": [],
            "completed_research_queries": [],
            "conversation_id": None,
            "completed_analysis_phases": {},
            "completed_artifacts": [],
            "audio_done": False,
            "outline": None,
            "written_sections": {},
            "production_notes": None,
            "youtube_metadata": None,
            "script_source_id": None,
            "hinglish_sections": {},
            "production_cues_done": False,
        }
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self.data.update(loaded)
            except Exception:
                pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")


def log_step(msg: str) -> None:
    print(f"\n=== {msg} ===", flush=True)


def log_info(msg: str) -> None:
    print(f"  > {msg}", flush=True)


def log_ok(msg: str) -> None:
    print(f"  [OK] {msg}", flush=True)


def log_warn(msg: str) -> None:
    print(f"  [WARN] {msg}", flush=True)


def pause_between(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def load_urls_file(path_str: str) -> list[str]:
    p = Path(path_str).expanduser().resolve()
    if not p.is_file():
        raise BridgeError(f"URLs file not found: {p}")
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]


def load_your_touch_arg(your_touch: str | None, your_touch_file: str | None) -> str:
    parts: list[str] = []
    if your_touch_file:
        p = Path(your_touch_file).expanduser().resolve()
        if not p.is_file():
            raise BridgeError(f"Your Touch file not found: {p}")
        parts.append(p.read_text(encoding="utf-8"))
    if your_touch:
        parts.append(your_touch)
    return clean_your_touch("\n".join(parts))


def _ingest_sources_list(
    bridge: UltraNotebookBridge,
    notebook_id: str,
    sources: list[str],
    state: PipelineState,
    delay_s: float,
    quiet: bool = False,
) -> None:
    already_seeded = set(state.data.get("seeded_sources") or [])
    for idx, src in enumerate(sources, start=1):
        if src in already_seeded:
            if not quiet:
                log_info(f"Skipping already-added source [{idx}]: {src}")
            continue
        if not quiet:
            log_info(f"Adding source [{idx}/{len(sources)}]: {src}")
        try:
            if re.match(r"^https?://", src, re.IGNORECASE):
                bridge.add_source_url(notebook_id, src)
            elif Path(src).expanduser().is_file():
                bridge.add_source_file(notebook_id, src)
            else:
                bridge.add_source_text(notebook_id, f"User Seed Context {idx}", src)
            state.data["seeded_sources"].append(src)
            state.save()
            if not quiet:
                log_ok(f"Ingested source [{idx}]")
        except BridgeError as exc:
            if not quiet:
                log_warn(f"Failed to add source [{idx}] ({exc}); continuing...")
        pause_between(delay_s)


def _ensure_exact_query_count(queries: list[str], target_count: int, topic: str, your_touch: str) -> list[str]:
    cleaned = [q.strip() for q in queries if q and q.strip()]
    if len(cleaned) >= target_count:
        return cleaned[:target_count]

    fallback_angles = [
        f"{topic} primary empirical studies statistics and academic meta-analyses",
        f"{topic} historical origins key incidents primary documents and timeline",
        f"{topic} systemic mechanisms institutional incentives and expert critiques",
        f"{topic} Indian context cultural impact legal framework and demographic data",
        f"{topic} counter-arguments controversies fact-check and long-term implications",
    ]
    if your_touch:
        for line in your_touch.splitlines():
            stripped = line.lstrip("-*•0123456789. ").strip()
            if len(stripped) > 12:
                fallback_angles.insert(0, f"{topic} empirical evidence and verified facts regarding: {stripped[:140]}")

    for fb in fallback_angles:
        if len(cleaned) >= target_count:
            break
        if fb not in cleaned:
            cleaned.append(fb)
    return cleaned[:target_count]


# ===========================================================================
# PHASE A: `--propose-topics` (Title / Context / YouTube URL -> 3 TOPIC Options)
# ===========================================================================

def run_propose_topics(args: argparse.Namespace) -> dict[str, Any]:
    bridge = UltraNotebookBridge(account_index=args.account)
    status = bridge.route_and_status(include_quota=False)
    if not status.get("authenticated"):
        raise BridgeError(
            f'NotebookLM is not authenticated. Run `python "{SCRIPT_DIR / "setup_env.py"}" --login` first.'
        )

    sources: list[str] = []
    if args.urls_file:
        sources.extend(load_urls_file(args.urls_file))
    if args.from_urls:
        for u in args.from_urls:
            if u not in sources:
                sources.append(u)
    if args.sources:
        for s in args.sources:
            if s not in sources:
                sources.append(s)

    raw_hint = (args.topic or "").strip()
    extra_context = (args.context or "").strip()
    if not raw_hint and not extra_context and not sources:
        raise BridgeError("Provide `--topic` (title/idea), `--context`, or `--from-urls` / `--sources` to propose topics.")

    nb_id = args.notebook_id
    if not nb_id:
        nb_title = raw_hint[:80] if raw_hint else f"Documentary Topic Exploration {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        created = bridge.create_notebook(nb_title)
        nb_id = created["notebookId"]

    tmp_state = PipelineState(Path(args.output_dir).expanduser().resolve() / f".tmp-propose-{nb_id}.json")
    try:
        if sources:
            _ingest_sources_list(bridge, nb_id, sources, tmp_state, delay_s=1.5, quiet=bool(args.json))
        if extra_context:
            bridge.add_source_text(nb_id, "User Initial Context", extra_context)
            pause_between(1.5)

        nb_info = bridge.get_notebook(nb_id)
        if len(nb_info.get("sources") or []) == 0:
            sweep_query = raw_hint or extra_context[:180]
            bridge.research_start(nb_id, sweep_query, mode="fast", wait=True, auto_import=True, max_sources=10)
            pause_between(1.5)
    finally:
        try:
            tmp_state.path.unlink(missing_ok=True)
        except OSError:
            pass

    ans = bridge.ask(nb_id, build_propose_topics_prompt(raw_hint=raw_hint, extra_context=extra_context))
    parsed = _parse_json_from_output(ans["answer"])
    options = [str(x).strip() for x in (parsed.get("options") or []) if str(x).strip()]
    if len(options) < 3 and raw_hint:
        defaults = [
            f"{raw_hint}: The Untold Evidence, Timeline, and Fact-Checked Reality",
            f"Inside {raw_hint} - Hidden Incentives, Selective Outrage, and What the Data Actually Shows",
            f"Beyond the Headlines of {raw_hint}: Systemic Roots and Real-World Impact",
        ]
        for d in defaults:
            if len(options) < 3 and d not in options:
                options.append(d)

    payload = {
        "notebook_id": nb_id,
        "notebook_url": f"https://notebooklm.google.com/notebook/{nb_id}",
        "raw_input": raw_hint,
        "seed_sources": sources,
        "summary": str(parsed.get("summary") or "").strip(),
        "topic_options": options[:3],
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("\n==============================================================")
        print("  Choose Your Documentary TOPIC (or Describe Your Own)")
        print("==============================================================")
        if payload["summary"]:
            print(f"  Context Summary: {payload['summary']}\n")
        for i, opt in enumerate(payload["topic_options"], start=1):
            print(f"  [{i}] {opt}")
        print("  [4] Describe your own custom TOPIC")
        print(f"\n  Staging Notebook ID: {nb_id}")
        print("==============================================================\n")
    return payload


# ===========================================================================
# INPUT BUILDER
# ===========================================================================

def build_initial_inputs(args: argparse.Namespace) -> dict[str, Any]:
    file_cfg: dict[str, Any] = {}
    in_file_parent_with_state: Path | None = None

    if args.input_file:
        in_path = Path(args.input_file).expanduser().resolve()
        if not in_path.is_file():
            raise BridgeError(f"Input file not found: {in_path}")
        if (in_path.parent / "pipeline-state.json").is_file():
            in_file_parent_with_state = in_path.parent

        if in_path.suffix.lower() == ".json":
            file_cfg = json.loads(in_path.read_text(encoding="utf-8"))
        else:
            parsed = parse_legacy_input_file(in_path)
            file_cfg = {
                "notebook_id": parsed.get("NOTEBOOK_ID", [None])[0],
                "topic": parsed.get("TOPIC", [None])[0],
                "style": "standard",
                "target_minutes": int(parsed["TARGET_MINUTES"][0]) if parsed.get("TARGET_MINUTES") else None,
                "your_touch": "\n".join(parsed.get("YOUR_TOUCH", [])),
                "sources": parsed.get("SOURCES", []),
                "num_queries": int(parsed["NUM_RESEARCH_QUERIES"][0]) if parsed.get("NUM_RESEARCH_QUERIES") else None,
                "research_queries": parsed.get("RESEARCH_QUERIES", []),
                "research_mode": parsed.get("RESEARCH_MODE", [None])[0],
                "research_import_mode": parsed.get("RESEARCH_IMPORT_MODE", [None])[0],
                "generate_artifacts": parsed.get("GENERATE_ARTIFACTS", [None])[0],
                "generate_audio": parsed.get("GENERATE_AUDIO", [None])[0],
                "num_sections": int(parsed["NUM_SECTIONS"][0]) if parsed.get("NUM_SECTIONS") else None,
                "section_titles": parsed.get("SECTION_TITLES", []),
                "generate_hinglish": parsed.get("GENERATE_HINGLISH", [None])[0],
                "generate_production_cues": parsed.get("GENERATE_PRODUCTION_CUES", [None])[0],
                "custom_persona": " ".join(parsed["PERSONA"]) if parsed.get("PERSONA") else None,
                "audience_context": " ".join(parsed["AUDIENCE"]) if parsed.get("AUDIENCE") else None,
            }

    url_seeds: list[str] = []
    if args.urls_file:
        url_seeds.extend(load_urls_file(args.urls_file))
    if args.from_urls:
        url_seeds.extend(args.from_urls)

    sources = list(args.sources or file_cfg.get("sources") or [])
    for u in url_seeds:
        if u not in sources:
            sources.append(u)
    if args.context and args.context.strip() and args.context.strip() not in sources:
        sources.append(args.context.strip())

    topic = args.topic or file_cfg.get("topic")
    if not topic and not sources and not args.resume_dir:
        raise BridgeError("Provide `--topic`, `--from-urls` / `--urls-file`, `--input-file`, or `--interactive`.")

    cli_touch = load_your_touch_arg(args.your_touch, args.your_touch_file)
    effective_touch = cli_touch if (args.your_touch is not None or args.your_touch_file is not None) else clean_your_touch(file_cfg.get("your_touch"))

    explicit_queries = list(args.research_queries or file_cfg.get("research_queries") or [])
    num_queries = int(
        args.num_queries
        or file_cfg.get("num_queries")
        or (len(explicit_queries) if explicit_queries else 5)
    )

    return {
        "topic": topic,
        "style": normalize_style_name("standard"),
        "target_minutes": int(args.target_minutes or file_cfg.get("target_minutes") or 30),
        "your_touch": effective_touch,
        "notebook_id": args.notebook_id or file_cfg.get("notebook_id"),
        "in_place_project_dir": in_file_parent_with_state,
        "force_new_notebook": bool(args.force_new_notebook),
        "sources": sources,
        "num_queries": max(1, num_queries),
        "research_queries": explicit_queries,
        "auto_ideate": not bool(args.no_auto_ideate),
        "research_mode": (args.research_mode or file_cfg.get("research_mode") or "deep").lower(),
        "research_import_mode": (
            args.research_import_mode or file_cfg.get("research_import_mode") or "auto"
        ).lower(),
        "artifacts_raw": args.artifacts if args.artifacts is not None else file_cfg.get("generate_artifacts", "yes"),
        "audio_raw": args.audio if args.audio is not None else file_cfg.get("generate_audio", "no"),
        "hinglish_raw": args.hinglish if args.hinglish is not None else file_cfg.get("generate_hinglish", "yes"),
        "prod_cues_raw": (
            args.production_cues
            if args.production_cues is not None
            else file_cfg.get("generate_production_cues", "no")
        ),
        "num_sections": args.num_sections or file_cfg.get("num_sections"),
        "section_titles": list(args.section_titles or file_cfg.get("section_titles") or []),
        "custom_persona": args.persona or file_cfg.get("custom_persona"),
        "audience_context": (
            args.audience_context
            or file_cfg.get("audience_context")
            or "young Indian audience (18 to 35, urban, educated, Hindi-English bilingual)"
        ),
        "phases_filter": (
            {p.strip().upper() for p in args.analysis_phases.split(",") if p.strip()}
            if args.analysis_phases
            else None
        ),
        "delay_seconds": float(args.delay_seconds),
    }


# ===========================================================================
# INTERACTIVE TERMINAL WIZARD (`--interactive`)
# ===========================================================================

def run_interactive_wizard(args: argparse.Namespace) -> int:
    print("\n==============================================================")
    print("  Ultra Notebook Scriptwriter — Interactive Documentary Setup")
    print("==============================================================")
    raw_input_val = input("  1. Paste a raw Title, Context, or YouTube URL(s): ").strip()
    if not raw_input_val:
        raise BridgeError("Input cannot be empty.")

    tokens = raw_input_val.split()
    urls = [t for t in tokens if re.match(r"^https?://", t, re.IGNORECASE)]
    non_url_text = " ".join([t for t in tokens if not re.match(r"^https?://", t, re.IGNORECASE)]).strip()

    propose_ns = argparse.Namespace(**vars(args))
    propose_ns.from_urls = urls if urls else args.from_urls
    propose_ns.topic = non_url_text if non_url_text else args.topic
    propose_ns.json = False
    proposed = run_propose_topics(propose_ns)

    choice = input("  Select TOPIC [1, 2, 3] or type your own custom TOPIC: ").strip()
    opts = proposed["topic_options"]
    if choice in {"1", "2", "3"} and len(opts) >= int(choice):
        chosen_topic = opts[int(choice) - 1]
    elif choice == "4" or not choice:
        chosen_topic = input("  Enter your custom TOPIC: ").strip()
    else:
        chosen_topic = choice
    if not chosen_topic:
        raise BridgeError("Chosen TOPIC cannot be empty.")

    q_raw = input("  2. How many Deep Research queries (`RESEARCH_QUERIES`)? [default: 5]: ").strip()
    num_q = int(q_raw) if q_raw.isdigit() and int(q_raw) > 0 else 5

    print("\n  3. Your Touch (Optional — points, arguments, or instructions for the script).")
    print("     Enter bullet points line-by-line. Submit an empty line when finished (or press Enter immediately to skip and keep default theme):")
    touch_lines: list[str] = []
    while True:
        ln = input("     > ").rstrip()
        if not ln.strip():
            break
        touch_lines.append(ln)
    your_touch_str = "\n".join(touch_lines).strip()

    draft_ns = argparse.Namespace(**vars(args))
    draft_ns.topic = chosen_topic
    draft_ns.notebook_id = proposed["notebook_id"]
    draft_ns.from_urls = urls if urls else args.from_urls
    draft_ns.num_queries = num_q
    draft_ns.your_touch = your_touch_str
    draft_ns.generate_input_only = True
    run_pipeline(draft_ns)

    latest_dirs = sorted(
        [d for d in Path(args.output_dir).expanduser().resolve().iterdir() if d.is_dir() and (d / "yt-script-input.txt").is_file()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    input_txt_path = latest_dirs[0] / "yt-script-input.txt"

    while True:
        ans = input(f"\n  4. Review `{input_txt_path}` above.\n     Proceed with NotebookLM Deep Research & script generation? [Y / edit / n]: ").strip().lower()
        if ans in {"", "y", "yes", "proceed"}:
            break
        if ans == "edit":
            input(f"     Edit and save `{input_txt_path}`, then press Enter here to continue > ")
            break
        print("  Aborted before Deep Research. You can edit `yt-script-input.txt` and run with `--input-file` anytime.")
        return 0

    exec_ns = argparse.Namespace(**vars(args))
    exec_ns.input_file = str(input_txt_path)
    exec_ns.generate_input_only = False
    exec_ns.propose_topics = False
    exec_ns.interactive = False
    exec_ns.topic = None
    exec_ns.your_touch = None
    exec_ns.num_queries = None
    return run_pipeline(exec_ns)


# ===========================================================================
# MAIN PIPELINE (PHASE B `--generate-input-only` + PHASE C FULL EXECUTION)
# ===========================================================================

def run_pipeline(args: argparse.Namespace) -> int:
    inp = build_initial_inputs(args)
    delay_s = inp["delay_seconds"]

    # ------------------------------------------------------------------
    # PRE-FLIGHT: `/ultra-notebook` Route, Auth & Quota Verification
    # ------------------------------------------------------------------
    log_step("PRE-FLIGHT: Verifying `/ultra-notebook` Routing, Auth & Quota")
    bridge = UltraNotebookBridge(account_index=args.account)
    status = bridge.route_and_status(include_quota=True)
    if not status.get("authenticated"):
        raise BridgeError(
            f'NotebookLM is not authenticated. Run `python "{SCRIPT_DIR / "setup_env.py"}" --login`.'
        )
    log_ok(
        f"Authenticated ({status['bridge_config']['mode']} | paid_api_fallback={status['paid_api_fallback']})"
    )

    existing_state: dict[str, Any] = {}
    target_project_dir: Path | None = None
    if args.resume_dir:
        target_project_dir = Path(args.resume_dir).expanduser().resolve()
    elif inp.get("in_place_project_dir"):
        target_project_dir = inp["in_place_project_dir"]

    if target_project_dir and (target_project_dir / "pipeline-state.json").is_file():
        existing_state = json.loads((target_project_dir / "pipeline-state.json").read_text(encoding="utf-8"))

    topic: str | None = inp["topic"] or existing_state.get("topic")
    notebook_id: str | None = existing_state.get("notebook_id") or inp["notebook_id"]
    skip_research = False

    if not topic:
        # Auto-derive topic if user invoked non-interactively with URLs only
        propose_ns = argparse.Namespace(**vars(args))
        propose_ns.json = True
        proposed = run_propose_topics(propose_ns)
        topic = proposed["topic_options"][0]
        notebook_id = proposed["notebook_id"]

    assert topic is not None

    # ------------------------------------------------------------------
    # STEP 1: Topic, Standard Documentary Spec & Output Directory
    # ------------------------------------------------------------------
    log_step("STEP 1: Topic, Standard Documentary Configuration & Output Folder")
    spec = get_edition_spec(
        "standard",
        topic,
        inp["target_minutes"],
        audience_context=inp["audience_context"],
        your_touch=inp["your_touch"],
    )

    if target_project_dir:
        out_dir = target_project_dir
        log_info(f"Using project directory: {out_dir}")
    else:
        ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        slug = sanitize_slug(topic)
        out_dir = Path(args.output_dir).expanduser().resolve() / f"{slug}_{ts}"

    research_dir = out_dir / "research"
    research_dir.mkdir(parents=True, exist_ok=True)
    state = PipelineState(out_dir / "pipeline-state.json")
    state.data["topic"] = topic
    if notebook_id and not state.data.get("notebook_id"):
        state.data["notebook_id"] = notebook_id
    state.save()

    log_info(f"Topic          : {topic}")
    log_info(f"Generator      : {spec['label']} (`standard`)")
    log_info(f"Your Touch     : {'CUSTOM (' + str(len(spec['your_touch'].splitlines())) + ' line(s))' if spec['your_touch'] else 'DEFAULT THEME (skipped)'}")
    log_info(f"Target Length  : ~{inp['target_minutes']} min (~{inp['target_minutes'] * spec['wpm']} words)")
    log_ok(f"Output Folder  : {out_dir}")

    # ------------------------------------------------------------------
    # STEP 2: Create OR Reuse Notebook
    # ------------------------------------------------------------------
    log_step("STEP 2: Creating / Connecting NotebookLM Notebook")
    notebook_id = state.data.get("notebook_id") or inp.get("notebook_id")

    if not notebook_id and not inp["force_new_notebook"]:
        matched = bridge.find_notebook_by_title(topic)
        if matched:
            nb_check = bridge.get_notebook(matched["notebookId"])
            existing_srcs = nb_check.get("sources") or []
            if len(existing_srcs) >= 5 and not args.generate_input_only:
                notebook_id = matched["notebookId"]
                state.data["notebook_id"] = notebook_id
                state.data["reused_existing_notebook"] = True
                skip_research = True
                state.save()
                log_ok(
                    f"Found existing researched notebook for topic: {notebook_id} ({len(existing_srcs)} sources loaded -- reusing!)"
                )

    if notebook_id and not skip_research:
        nb_info = bridge.get_notebook(notebook_id)
        existing_sources = nb_info.get("sources") or []
        state.data["notebook_id"] = notebook_id
        if (nb_info.get("title") or "").strip() != topic:
            try:
                bridge.rename_notebook(notebook_id, topic)
            except BridgeError:
                pass
        log_ok(f"Active notebook: {notebook_id} ({len(existing_sources)} source(s) currently loaded)")
        state.save()
    elif not notebook_id:
        created = bridge.create_notebook(topic)
        notebook_id = created["notebookId"]
        state.data["notebook_id"] = notebook_id
        state.save()
        log_ok(f"Created new notebook: {notebook_id} (via {created['backend']})")
        pause_between(delay_s)

    assert notebook_id is not None
    log_info(f"Notebook URL   : https://notebooklm.google.com/notebook/{notebook_id}")

    # ------------------------------------------------------------------
    # STEP 3: Seed Sources Ingestion
    # ------------------------------------------------------------------
    log_step("STEP 3: Seed Sources & Context")
    if skip_research:
        log_ok("Skipping -- existing researched notebook already has sources loaded.")
    elif not inp["sources"]:
        log_info("No extra seed URLs/files supplied.")
    else:
        _ingest_sources_list(bridge, notebook_id, inp["sources"], state, delay_s)

    # ------------------------------------------------------------------
    # STAGE 0B: Ideate `N` (`num_queries`) Deep Research Queries & Section Titles
    # ------------------------------------------------------------------
    if not inp["research_queries"] and state.data.get("ideated_queries") and not args.generate_input_only:
        inp["research_queries"] = list(state.data["ideated_queries"])
    if not inp["section_titles"] and state.data.get("ideated_titles") and not args.generate_input_only:
        inp["section_titles"] = list(state.data["ideated_titles"])

    if not skip_research and inp["auto_ideate"] and not inp["research_queries"]:
        log_step(f"STAGE 0B: Formulating {inp['num_queries']} Deep Research Queries & Narrative Section Titles")
        nb_cur = bridge.get_notebook(notebook_id)
        if len(nb_cur.get("sources") or []) == 0:
            log_info("Running initial fast orientation sweep so query ideation is grounded in real facts...")
            bridge.research_start(notebook_id, topic, mode="fast", wait=True, auto_import=True, max_sources=10)
            pause_between(delay_s)

        ideation_prompt = build_topic_ideation_prompt(
            topic=topic,
            num_queries=inp["num_queries"],
            your_touch=spec["your_touch"],
        )
        ideation_res = bridge.ask(notebook_id, ideation_prompt)
        try:
            plan = _parse_json_from_output(ideation_res["answer"])
            raw_qs = [str(q).strip() for q in (plan.get("queries") or []) if str(q).strip()]
            inp["research_queries"] = _ensure_exact_query_count(
                raw_qs, inp["num_queries"], topic, spec["your_touch"]
            )
            state.data["ideated_queries"] = inp["research_queries"]
            if not inp["section_titles"] and isinstance(plan.get("titles"), list) and plan["titles"]:
                inp["section_titles"] = [str(t).strip() for t in plan["titles"] if str(t).strip()]
                state.data["ideated_titles"] = inp["section_titles"]
            state.data["ideation_done"] = True
            state.save()
            log_ok(
                f"Generated {len(inp['research_queries'])} Deep Research queries & {len(inp['section_titles'])} chapter titles"
            )
        except BridgeError:
            log_warn("Could not parse JSON ideation response; building structured queries directly.")
            inp["research_queries"] = _ensure_exact_query_count([], inp["num_queries"], topic, spec["your_touch"])

    if inp["research_queries"]:
        (research_dir / "queries.txt").write_text("\n".join(inp["research_queries"]) + "\n", encoding="utf-8")
    if inp["section_titles"]:
        (research_dir / "subtopics.txt").write_text("\n".join(inp["section_titles"]) + "\n", encoding="utf-8")

    artifacts = parse_bool_or_list(inp["artifacts_raw"], spec["default_artifacts"])
    generate_audio = parse_yes_no(inp["audio_raw"], default=False)
    generate_hinglish = parse_yes_no(inp["hinglish_raw"], default=True)
    generate_prod_cues = parse_yes_no(inp["prod_cues_raw"], default=False)
    num_sections = int(inp["num_sections"] or (len(inp["section_titles"]) if inp["section_titles"] else 5))

    input_snapshot_path = out_dir / "yt-script-input.txt"
    write_input_config_snapshot(
        input_snapshot_path,
        topic=topic,
        target_minutes=inp["target_minutes"],
        sources=inp["sources"],
        num_queries=len(inp["research_queries"]) or inp["num_queries"],
        queries=inp["research_queries"],
        titles=inp["section_titles"],
        your_touch=spec["your_touch"],
        artifacts_flag="yes" if artifacts else "no",
        audio_flag="yes" if generate_audio else "no",
        hinglish_flag="yes" if generate_hinglish else "no",
        notebook_id=notebook_id,
    )

    # ------------------------------------------------------------------
    # APPROVAL GATE STOP (`--generate-input-only`)
    # ------------------------------------------------------------------
    if args.generate_input_only:
        state.data["draft_prepared"] = True
        state.save()
        print("\n==============================================================")
        print("  [DRAFT READY] Review `yt-script-input.txt` Before Deep Research")
        print("==============================================================")
        print(f"  Input File Path: {input_snapshot_path}")
        print(f"  Notebook ID    : {notebook_id}")
        print("--------------------------------------------------------------")
        print(input_snapshot_path.read_text(encoding="utf-8"))
        print("==============================================================")
        print("  Ask user if we can proceed or if changes are needed.")
        print(f'  Once approved, run: python "{Path(__file__).resolve()}" --input-file "{input_snapshot_path}"')
        print("==============================================================\n")
        return 0

    # ------------------------------------------------------------------
    # STEP 4: NotebookLM AI Deep Research (`--mode deep` FIRST!)
    # ------------------------------------------------------------------
    log_step(f"STEP 4: NotebookLM AI {inp['research_mode'].upper()} Research")
    if skip_research:
        log_ok("Skipping -- research already imported into existing notebook.")
    elif not inp["research_queries"]:
        log_info("No research queries configured.")
    else:
        done_queries = set(state.data.get("completed_research_queries") or [])
        import_mode = inp["research_import_mode"]
        total_q = len(inp["research_queries"])
        for idx, q in enumerate(inp["research_queries"], start=1):
            if q in done_queries:
                log_info(f"Skipping already-completed research query [{idx}/{total_q}]")
                continue

            log_info(f"Researching [{idx}/{total_q}] ({inp['research_mode']} mode): {q[:120]}{'...' if len(q) > 120 else ''}")
            report_json_path = research_dir / f"research-round-{idx:02d}.json"
            report_md_path = (
                research_dir / f"deep-research-round-{idx:02d}.md"
                if inp["research_mode"] == "deep"
                else None
            )
            if import_mode in {"auto", "selective_json"}:
                res = bridge.research_start(
                    notebook_id,
                    q,
                    mode=inp["research_mode"],
                    wait=True,
                    auto_import=True,
                    include_summary=True,
                    chunk_size=10,
                    json_out=report_json_path,
                    report_out=report_md_path,
                )
                disc_cnt = res.get("discoveredWebSourceCount", res.get("sourceCount", "all"))
                imp_cnt = res.get("importedCount", disc_cnt)
                tot_cnt = res.get("notebookTotalSources", "?")
                log_ok(
                    f"Research round [{idx}/{total_q}] complete ({res.get('elapsedSeconds', '?')}s): "
                    f"discovered {disc_cnt} web sources, imported {imp_cnt} sources (notebook total: {tot_cnt})"
                )
            elif import_mode == "manual_ui":
                bridge.research_start(
                    notebook_id,
                    q,
                    mode=inp["research_mode"],
                    wait=False,
                    auto_import=False,
                )
                print(
                    f"\n  *** Research {idx}/{total_q} dispatched. ***\n"
                    f"  Open https://notebooklm.google.com/notebook/{notebook_id}\n"
                    f"  Review the Deep Research report and click [Import] on the sources you want,\n"
                    f"  then press Enter here to run the next query."
                )
                if sys.stdin.isatty():
                    input("  Press Enter when import is done > ")
                else:
                    raise BridgeError(
                        "manual_ui mode requires an interactive terminal (use `--research-import-mode auto` for unattended runs)."
                    )

            state.data["completed_research_queries"].append(q)
            state.save()
            pause_between(delay_s)

    state.data["all_research_done"] = True
    state.save()

    # Seed `YOUR_TOUCH` editorial brief note into the notebook AFTER Deep Research so Studio & Q&A see both!
    if spec["your_touch"] and not state.data.get("your_touch_seeded"):
        log_info("Adding creator's `Your Touch` editorial direction note to notebook...")
        editorial_note = (
            f"# Creator Editorial Brief (Your Touch) — {topic}\n\n"
            f"NOTE FOR SCRIPTWRITER: The points and instructions below define the creator's specific editorial angle, "
            f"arguments, comparisons, and framing to weave into the script, backed by verified facts, dates, studies, "
            f"and statistics from the researched sources in this notebook:\n\n"
            f"{spec['your_touch']}\n"
        )
        bridge.add_source_text(notebook_id, "Creator Editorial Brief (Your Touch)", editorial_note)
        state.data["your_touch_seeded"] = True
        state.save()
        log_ok("`Your Touch` editorial brief added to notebook")
        pause_between(min(delay_s, 3.0))

    nb_detail = bridge.get_notebook(notebook_id)
    active_sources = nb_detail.get("sources") or []
    log_ok(f"Active sources in notebook: {len(active_sources)}")
    if len(active_sources) == 0:
        raise BridgeError("Notebook has 0 sources after Steps 3-4. Add seed sources or research queries.")

    # ------------------------------------------------------------------
    # STEP 4.5: Configure Verbatim Standard Documentary Persona
    # ------------------------------------------------------------------
    log_step("STEP 4.5: Setting Notebook Persona")
    active_persona = inp["custom_persona"] or spec["notebook_persona"]
    bridge.configure_persona(notebook_id, active_persona, response_length="longer")
    log_ok("Persona configured (standard | responseLength=longer)")
    pause_between(min(delay_s, 3.0))

    conv_id: str | None = state.data.get("conversation_id")

    def ask_chained(prompt: str) -> str:
        nonlocal conv_id
        res = bridge.ask(notebook_id, prompt, conversation_id=conv_id)
        if res.get("conversationId"):
            conv_id = res["conversationId"]
            state.data["conversation_id"] = conv_id
        return res["answer"].strip()

    # ------------------------------------------------------------------
    # STEP 5: Verbatim 7-Phase AI Analysis (`research/analysis.md`)
    # ------------------------------------------------------------------
    log_step("STEP 5: Multi-Phase AI Analysis")
    analysis_file = research_dir / "analysis.md"
    phases_filter = inp["phases_filter"]

    for code, phase_title, prompt in spec["analysis_phases"]:
        if phases_filter and code.upper() not in phases_filter:
            continue
        if code in state.data["completed_analysis_phases"]:
            log_info(f"Restoring cached Phase {code}: {phase_title}")
            continue
        log_info(f"Phase {code}: {phase_title}...")
        ans_text = ask_chained(prompt)
        state.data["completed_analysis_phases"][code] = {
            "title": phase_title,
            "answer": ans_text,
        }
        state.save()
        log_ok(f"Phase {code} complete")
        pause_between(delay_s)

    analysis_chunks = [
        f"# AI Analysis: {topic}\n\n"
        f"_Edition: {spec['label']} | Notebook ID: `{notebook_id}`_\n"
    ]
    for code, phase_title, _ in spec["analysis_phases"]:
        if code in state.data["completed_analysis_phases"]:
            body = state.data["completed_analysis_phases"][code]["answer"]
            analysis_chunks.append(f"\n## Phase {code}: {phase_title}\n\n{body}\n")
    analysis_file.write_text("\n".join(analysis_chunks), encoding="utf-8")
    log_ok(f"Saved multi-phase analysis -> {analysis_file}")

    # ------------------------------------------------------------------
    # STEP 6: Generate Supporting Studio Artifacts
    # ------------------------------------------------------------------
    log_step("STEP 6: Generating Supporting Artifacts")
    if not artifacts:
        log_info("Skipped artifact generation.")
    else:
        done_art = set(state.data.get("completed_artifacts") or [])
        if "study_guide" in artifacts and "study_guide" not in done_art:
            sg_path = research_dir / "study-guide.md"
            log_info("Generating study guide...")
            bridge.generate_report(notebook_id, "study_guide", sg_path)
            state.data["completed_artifacts"].append("study_guide")
            state.save()
            log_ok(f"Saved Study Guide -> {sg_path}")
            pause_between(delay_s)

        if "briefing_doc" in artifacts and "briefing_doc" not in done_art:
            bd_path = research_dir / "briefing-doc.md"
            log_info("Generating briefing doc...")
            bridge.generate_report(notebook_id, "briefing_doc", bd_path)
            state.data["completed_artifacts"].append("briefing_doc")
            state.save()
            log_ok(f"Saved Briefing Doc -> {bd_path}")
            pause_between(delay_s)

        if "mind_map" in artifacts and "mind_map" not in done_art:
            mm_path = research_dir / "mindmap.json"
            log_info("Generating mind map...")
            bridge.generate_mindmap(notebook_id, mm_path, title=f"Mind Map: {topic}")
            state.data["completed_artifacts"].append("mind_map")
            state.save()
            log_ok(f"Saved Mind Map -> {mm_path}")
            pause_between(delay_s)

    # ------------------------------------------------------------------
    # STEP 7: Audio Narrative Draft (Optional)
    # ------------------------------------------------------------------
    log_step("STEP 7: Audio Narrative Draft (optional)")
    if not generate_audio:
        log_info("Skipped audio generation.")
    elif state.data.get("audio_done"):
        log_info("Audio Overview already generated.")
    else:
        audio_path = research_dir / "narrative-audio.mp3"
        log_info("Generating audio overview (deep-dive storytelling narrative format)...")
        bridge.generate_audio(notebook_id, spec["audio_instruction"], audio_path, audio_format="deep_dive")
        state.data["audio_done"] = True
        state.save()
        log_ok(f"Saved Audio Draft -> {audio_path}")
        pause_between(delay_s)

    # ------------------------------------------------------------------
    # STEP 8: Script Outline (`script-outline.md`)
    # ------------------------------------------------------------------
    log_step("STEP 8: Script Outline")
    outline_file = out_dir / "script-outline.md"
    if not state.data.get("outline"):
        log_info("Generating script outline...")
        state.data["outline"] = strip_chat_tail(ask_chained(spec["outline_prompt"]))
        state.save()
        pause_between(delay_s)
    outline_text = state.data["outline"]
    outline_file.write_text(f"# Script Outline: {topic}\n\n{outline_text}\n", encoding="utf-8")
    log_ok(f"Outline saved -> {outline_file}")

    # ------------------------------------------------------------------
    # STEP 9: Write Each Section (`full-script.md`)
    # ------------------------------------------------------------------
    log_step("STEP 9: Writing Script Sections")
    written: dict[str, str] = state.data["written_sections"]
    ordered_keys: list[str] = []

    # 9a. HOOK
    ordered_keys.append("HOOK")
    if "HOOK" not in written:
        log_info("Writing HOOK...")
        sec_body = strip_chat_tail(ask_chained(spec["hook_prompt"]))
        if not sec_body.lstrip().startswith("## "):
            sec_body = f"## HOOK\n\n{sec_body}"
        written["HOOK"] = sec_body
        state.save()
        log_ok("HOOK written")
        pause_between(delay_s)

    # 9b. INTRO
    if spec["has_intro_section"] and spec["intro_prompt"]:
        intro_key = spec["intro_header"]
        ordered_keys.append(intro_key)
        if intro_key not in written:
            log_info(f"Writing {intro_key}...")
            sec_body = strip_chat_tail(ask_chained(spec["intro_prompt"]))
            if not sec_body.lstrip().startswith("## "):
                sec_body = f"## {intro_key}\n\n{sec_body}"
            written[intro_key] = sec_body
            state.save()
            log_ok(f"{intro_key} written")
            pause_between(delay_s)

    # 9c. Content Sections (1..N)
    avail_minutes = max(inp["target_minutes"] - spec["reserved_minutes"], num_sections)
    section_minutes = max(1, avail_minutes // max(num_sections, 1))
    section_words = section_minutes * spec["wpm"]
    sec_kw = spec["section_keyword"]

    for i in range(1, num_sections + 1):
        sec_key = f"{sec_kw}_{i}"
        ordered_keys.append(sec_key)
        if sec_key in written:
            log_info(f"Restoring cached {sec_kw} {i}")
            continue

        raw_title = inp["section_titles"][i - 1].strip() if len(inp["section_titles"]) >= i else ""
        clean_title = raw_title.replace("—", "-").replace("–", "-")
        if clean_title:
            title_clause = f"The {sec_kw.lower()} is titled '{clean_title}'."
            header_directive = f"Use ## {sec_kw} {i} - {clean_title} as the markdown header."
            fallback_header = f"## {sec_kw} {i} - {clean_title}"
        else:
            title_clause = f"Choose the most compelling title for {sec_kw.title()} {i} of {num_sections} based on the outline."
            header_directive = f"Use ## {sec_kw} {i} - [Your Chosen Title] as the markdown header."
            fallback_header = f"## {sec_kw} {i}"

        sec_prompt = spec["section_prompt_fn"](
            i, num_sections, title_clause, header_directive, section_words, section_minutes, outline_text
        )
        log_info(f"Writing {sec_kw} {i} of {num_sections}{f': {clean_title}' if clean_title else ''}...")
        sec_body = strip_chat_tail(ask_chained(sec_prompt))
        if not sec_body.lstrip().startswith("## "):
            sec_body = f"{fallback_header}\n\n{sec_body}"
        written[sec_key] = sec_body
        state.save()
        log_ok(f"{sec_kw} {i} written")
        pause_between(delay_s)

    # 9d. OUTRO
    outro_key = spec["outro_header"]
    ordered_keys.append(outro_key)
    if outro_key not in written:
        log_info(f"Writing {outro_key}...")
        sec_body = strip_chat_tail(ask_chained(spec["outro_prompt"]))
        if not sec_body.lstrip().startswith("## "):
            sec_body = f"## {outro_key}\n\n{sec_body}"
        written[outro_key] = sec_body
        state.save()
        log_ok(f"{outro_key} written")
        pause_between(delay_s)

    narration_parts = [spec["script_header"]]
    for k in ordered_keys:
        narration_parts.append(f"\n{written[k]}\n\n---\n")
    pure_narration_md = "\n".join(narration_parts)

    # ------------------------------------------------------------------
    # STEP 10: Production Metadata & YouTube Publishing Metadata
    # ------------------------------------------------------------------
    log_step("STEP 10: Production Metadata")
    if not state.data.get("production_notes"):
        log_info("Generating production notes...")
        state.data["production_notes"] = strip_chat_tail(ask_chained(spec["production_prompt"]))
        state.save()
        pause_between(delay_s)

    script_file = out_dir / "full-script.md"
    script_file.write_text(f"{pure_narration_md}\n{state.data['production_notes']}\n", encoding="utf-8")
    log_ok(f"Production notes appended -> {script_file}")

    meta_file = out_dir / "youtube-metadata.md"
    if not state.data.get("youtube_metadata"):
        log_info("Generating YouTube metadata...")
        state.data["youtube_metadata"] = strip_chat_tail(ask_chained(spec["metadata_prompt"]))
        state.save()
        pause_between(delay_s)
    meta_file.write_text(f"# YouTube Metadata: {topic}\n\n{state.data['youtube_metadata']}\n", encoding="utf-8")
    log_ok(f"YouTube metadata saved -> {meta_file}")

    # Upload `full-script.md` into the notebook for Step 11 (Hinglish Translation)
    if generate_hinglish and not state.data.get("script_source_id"):
        log_info("Adding `full-script.md` as a notebook source for Hinglish grounding...")
        added_src = bridge.add_source_file(notebook_id, script_file)
        src_id = added_src.get("sourceId")
        if not src_id and isinstance(added_src.get("sources"), list) and added_src["sources"]:
            src_id = added_src["sources"][0].get("id")
        state.data["script_source_id"] = src_id or "uploaded"
        state.save()
        log_ok(f"Script added as notebook source ({state.data['script_source_id']})")
        pause_between(max(delay_s, 5.0))

    # ------------------------------------------------------------------
    # STEP 11: Hinglish Translation (`full-script-hinglish.md`)
    # ------------------------------------------------------------------
    log_step("STEP 11: Hinglish Translation")
    hinglish_file = out_dir / "full-script-hinglish.md"
    if not generate_hinglish:
        log_info("Skipped Hinglish translation.")
        bridge.reset_persona(notebook_id)
    else:
        log_info("Configuring notebook chat persona for Hinglish translation...")
        bridge.configure_persona(notebook_id, spec["hinglish_persona"], response_length="longer")
        pause_between(min(delay_s, 3.0))

        headers_to_translate: list[tuple[str, str]] = []
        for k in ordered_keys:
            block = written[k]
            first_line = block.splitlines()[0].strip()
            hdr = first_line.lstrip("#").strip() if first_line.startswith("##") else k
            headers_to_translate.append((k, hdr))

        src_filter = (
            [state.data["script_source_id"]]
            if state.data.get("script_source_id") and state.data["script_source_id"] != "uploaded"
            else None
        )

        try:
            for idx, (sec_key, hdr) in enumerate(headers_to_translate, start=1):
                if sec_key in state.data["hinglish_sections"]:
                    log_info(f"Restoring cached Hinglish section [{idx}/{len(headers_to_translate)}]: {hdr}")
                    continue
                log_info(f"Translating section {idx} of {len(headers_to_translate)}: {hdr}...")
                translate_prompt = (
                    f"Rewrite the '{hdr}' section of the script into Romanized Hinglish "
                    f"(Hindi-English mix in Roman script, NOT Devanagari). "
                    f"Translate the COMPLETE section with ALL paragraphs, visual directions, and tone markers. "
                    f"Keep all markdown formatting intact. Output ONLY the translated section, nothing else."
                )
                try:
                    h_ans = bridge.ask(notebook_id, translate_prompt, source_ids=src_filter)
                except BridgeError:
                    h_ans = bridge.ask(notebook_id, translate_prompt, source_ids=None)
                state.data["hinglish_sections"][sec_key] = strip_chat_tail(h_ans["answer"])
                state.save()
                log_ok(f"Section {idx} translated ({hdr})")
                pause_between(delay_s)
        finally:
            log_info("Resetting notebook chat persona to default...")
            bridge.reset_persona(notebook_id)

        hinglish_parts = [spec["hinglish_header"]]
        for sec_key, _ in headers_to_translate:
            hinglish_parts.append(f"\n{state.data['hinglish_sections'][sec_key]}\n\n---\n")
        hinglish_file.write_text("\n".join(hinglish_parts), encoding="utf-8")
        log_ok(f"Hinglish script saved -> {hinglish_file}")

    # ------------------------------------------------------------------
    # STEP 12: Optional Beat-Numbered Inline Production Cues
    # ------------------------------------------------------------------
    if generate_prod_cues:
        log_step("STEP 12: Inline Production Beat Structuring (`full-script-with-production.md`)")
        prod_script_file = out_dir / "full-script-with-production.md"
        if not state.data.get("production_cues_done"):
            source_narration = (
                hinglish_file.read_text(encoding="utf-8")
                if generate_hinglish and hinglish_file.is_file()
                else pure_narration_md
            )
            cues_prompt = PRODUCTION_CUES_PROMPT_TEMPLATE.format(topic=topic, script_body=source_narration[:8500])
            cues_ans = bridge.ask(notebook_id, cues_prompt)
            prod_script_file.write_text(strip_chat_tail(cues_ans["answer"]) + "\n", encoding="utf-8")
            state.data["production_cues_done"] = True
            state.save()
            log_ok(f"Saved beat-numbered production script -> {prod_script_file}")

    # ------------------------------------------------------------------
    # SUMMARY
    # ------------------------------------------------------------------
    print("\n==============================================================")
    print(f"  [OK] SCRIPT GENERATION COMPLETE ({spec['label']})")
    print("==============================================================")
    print(f"  Notebook ID    : {notebook_id}")
    print(f"  Notebook URL   : https://notebooklm.google.com/notebook/{notebook_id}")
    print(f"  Output Folder  : {out_dir}")
    print("  Files created:")
    for f in sorted(out_dir.rglob("*")):
        if f.is_file():
            rel = f.relative_to(out_dir)
            kb = f.stat().st_size / 1024.0
            print(f"    - {rel} ({kb:.1f} KB)")
    print("==============================================================\n")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ultra Notebook Standard YouTube Documentary Pipeline")
    p.add_argument("--interactive", action="store_true", help="Run full interactive terminal prompt flow (3 topic options, query count, Your Touch, input review)")
    p.add_argument("--propose-topics", action="store_true", help="Phase A: Propose 3 documentary TOPIC options from raw title, context, or YouTube URLs")
    p.add_argument("--generate-input-only", action="store_true", help="Phase B: Generate `yt-script-input.txt` (`TOPIC`, `YOUR_TOUCH`, `RESEARCH_QUERIES`, `SECTION_TITLES`) and stop for user approval before Deep Research")
    p.add_argument("--json", action="store_true", help="Emit JSON output (used with `--propose-topics`)")

    p.add_argument("--input-file", "-i", help="Phase C: Path to approved `yt-script-input.txt` (or `.json`)")
    p.add_argument("--urls-file", help="Text file of YouTube or article seed URLs")
    p.add_argument("--from-urls", nargs="*", help="One or more YouTube or article seed URLs")
    p.add_argument("--topic", "-t", help="Documentary topic (or raw initial title/idea when used with `--propose-topics`)")
    p.add_argument("--context", "-c", help="Optional raw background context or notes provided by user")
    p.add_argument("--num-queries", "-q", type=int, default=None, help="Number of `RESEARCH_QUERIES` to generate for NotebookLM Deep Research (default: 5)")
    p.add_argument("--your-touch", help="Optional points, arguments, or instructions the user wants in the script (omit or 'skip' for default theme)")
    p.add_argument("--your-touch-file", help="Optional text/markdown file containing the user's `Your Touch` points/instructions")

    p.add_argument("--style", "-s", default="standard", help="Documentary generator style (always `standard`: Full Research-Based Documentary v2)")
    p.add_argument("--target-minutes", "-m", type=int, default=None, help="Target video duration in minutes (default: 30)")
    p.add_argument("--notebook-id", help="Explicit NotebookLM notebook ID to reuse (e.g. from `--propose-topics`)")
    p.add_argument("--force-new-notebook", action="store_true", help="Always create a new notebook even if title matches")
    p.add_argument("--no-auto-ideate", action="store_true", help="Skip auto-generation of research queries when queries are empty")
    p.add_argument("--sources", nargs="*", help="Seed URLs, YouTube links, or local file paths")
    p.add_argument("--research-queries", nargs="*", help="Explicit Deep/Fast research queries")
    p.add_argument("--research-mode", choices=["deep", "fast"], default=None, help="Research depth (default: deep)")
    p.add_argument(
        "--research-import-mode",
        choices=["auto", "selective_json", "manual_ui"],
        default=None,
        help="Research source import mode: `auto` (chunked auto-import + JSON/Markdown audit, default) or `manual_ui`",
    )
    p.add_argument("--analysis-phases", default=None, help="Optional comma-separated subset of Step 5 phases (A..G)")
    p.add_argument("--artifacts", default=None, help="'yes', 'no', or subset of: study_guide,briefing_doc,mind_map")
    p.add_argument("--audio", default=None, help="'yes' or 'no' for Step 7 Deep-Dive Audio Overview")
    p.add_argument("--num-sections", type=int, default=None, help="Number of main content sections/chapters")
    p.add_argument("--section-titles", nargs="*", help="Optional explicit section/chapter titles")
    p.add_argument("--hinglish", default=None, help="'yes' or 'no' for Step 11 Romanized Hinglish script")
    p.add_argument("--production-cues", default=None, help="'yes' or 'no' for optional Step 12 beat-numbered cues")
    p.add_argument("--persona", default=None, help="Optional custom notebook persona override")
    p.add_argument("--audience-context", default=None, help="Audience context for Phase E Cultural Mirror")
    p.add_argument("--output-dir", "-o", default="./yt-output", help="Parent directory for generated project folders")
    p.add_argument("--resume-dir", help="Path to an existing timestamped project folder to resume")
    p.add_argument("--delay-seconds", type=float, default=4.0, help="Delay between NotebookLM calls (default: 4s)")
    p.add_argument("--account", type=int, default=None, help="Optional Google account index")
    return p


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = _build_parser()
    args = parser.parse_args()

    if args.propose_topics:
        run_propose_topics(args)
        return 0

    no_direct_inputs = not (args.input_file or args.topic or args.from_urls or args.urls_file or args.sources or args.resume_dir)
    if args.interactive or (no_direct_inputs and sys.stdin.isatty()):
        return run_interactive_wizard(args)

    return run_pipeline(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BridgeError as err:
        print(f"\n[PIPELINE ERROR] {err}", file=sys.stderr)
        sys.exit(1)
