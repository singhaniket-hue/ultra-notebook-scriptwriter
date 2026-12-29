#!/usr/bin/env python3
"""
Environment Setup & Multi-Agent Skill Installer for `ultra-notebook-scriptwriter` (`setup_env.py`).

Supports two seamless runtime modes:
  1. `/ultra-notebook` Mode (Ultra Control Center detected):
     Verifies `ultra_route.py`, zero-paid-API guardrails, `notebook-studio` cookie/quota health,
     and optional Official `gemini-notebook` (`notebook.googleapis.com/mcp`) OAuth scope status.
  2. Portable Standalone Mode (for anyone installing this skill from GitHub):
     Installs `notebook-assistant` cleanly into `~/.notebook-assistant-cli` (`--ignore-scripts`),
     guides interactive Google NotebookLM browser sign-in (never asking for tokens in chat),
     and installs the skill into Antigravity, Claude Code, ChatGPT / OpenAI Codex, Cursor, and `.agents/skills`.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from ultra_notebook_bridge import BridgeError, UltraNotebookBridge, discover_bridge_config


def _find_npm_exe() -> str | None:
    found = shutil.which("npm")
    if found:
        return found
    if platform.system() == "Windows":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "npm.cmd"
        if candidate.is_file():
            return str(candidate)
    return None


def install_standalone_backend() -> int:
    cfg = discover_bridge_config()
    if cfg.notebook_assistant_cli is not None:
        print(f"[OK] NotebookLM backend already available ({cfg.mode}): {' '.join(cfg.notebook_assistant_cli)}")
        return 0

    npm_exe = _find_npm_exe()
    if not npm_exe or not cfg.node_exe:
        print(
            "[FAIL] Node.js 18+ and npm are required to install the standalone NotebookLM backend.\n"
            "       Install Node.js LTS from https://nodejs.org/ and re-run `python skills/ultra-notebook-scriptwriter/scripts/setup_env.py --install`.",
            file=sys.stderr,
        )
        return 1

    target_dir = Path.home() / ".notebook-assistant-cli"
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"[INFO] Installing `notebook-assistant` into isolated directory: {target_dir} ...")
    proc = subprocess.run(
        [npm_exe, "install", "--prefix", str(target_dir), "--ignore-scripts", "--no-audit", "--no-fund", "notebook-assistant"],
        text=True,
    )
    if proc.returncode != 0:
        print("[FAIL] npm install failed.", file=sys.stderr)
        return proc.returncode

    print("[OK] Installed standalone `notebook-assistant` backend.")
    return 0


def run_interactive_login() -> int:
    cfg = discover_bridge_config()
    if cfg.mode == "ultra-control-center" and cfg.ucc_root and cfg.ucc_python:
        auth_script = Path(cfg.ucc_root) / "scripts" / "ultra_auth.py"
        if auth_script.is_file():
            print("[INFO] Launching `/ultra-notebook` isolated profile login (`notebook-studio`)...")
            return subprocess.call([cfg.ucc_python, str(auth_script), "--service", "notebook-studio"])

    if not cfg.notebook_assistant_cli:
        rc = install_standalone_backend()
        if rc != 0:
            return rc
        cfg = discover_bridge_config()

    assert cfg.notebook_assistant_cli is not None
    env = os.environ.copy()
    if cfg.notebook_assistant_home:
        env["NOTEBOOK_ASSISTANT_HOME"] = cfg.notebook_assistant_home
    print("[INFO] Launching browser sign-in for Google NotebookLM (never paste cookies/tokens into chat)...")
    return subprocess.call([*cfg.notebook_assistant_cli, "auth", "login"], env=env)


def install_skill_to_agents(targets: list[str]) -> int:
    home = Path.home()
    dest_map = {
        "antigravity": [home / ".gemini" / "config" / "skills" / SKILL_DIR.name],
        "claude": [home / ".claude" / "skills" / SKILL_DIR.name],
        "codex": [home / ".codex" / "skills" / SKILL_DIR.name],
        "chatgpt": [
            home / ".codex" / "skills" / SKILL_DIR.name,
            home / ".agents" / "skills" / SKILL_DIR.name,
        ],
        "cursor": [home / ".cursor" / "skills" / SKILL_DIR.name],
        "agents": [home / ".agents" / "skills" / SKILL_DIR.name],
    }

    if "all" in targets:
        selected_names = ["antigravity", "claude", "codex", "agents", "cursor"]
    else:
        selected_names = targets

    copied_paths: set[Path] = set()
    for name in selected_names:
        for dest in dest_map[name]:
            resolved = dest.resolve()
            if resolved == SKILL_DIR.resolve() or resolved in copied_paths:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(
                SKILL_DIR,
                dest,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
            )
            copied_paths.add(resolved)
            print(f"[OK] Installed `{SKILL_DIR.name}` skill for {name} -> {dest}")
    return 0


def run_health_check(as_json: bool = False) -> int:
    cfg = discover_bridge_config()
    report: dict = {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "mode": cfg.mode,
        "paid_api_fallback": cfg.paid_api_fallback,
        "node_found": cfg.node_exe is not None,
        "backend_cli_found": cfg.notebook_assistant_cli is not None,
        "official_gemini_notebook_mcp_ready": cfg.official_mcp_ready,
        "authenticated": False,
        "quota_summary": None,
        "next_steps": [],
    }

    if not cfg.notebook_assistant_cli:
        report["next_steps"].append(
            f'Install backend: `python "{SCRIPT_DIR / "setup_env.py"}" --install`'
        )
    else:
        try:
            bridge = UltraNotebookBridge(cfg)
            status = bridge.route_and_status(include_quota=True)
            studio = status.get("studio_status", {})
            authed = bool(status.get("authenticated"))
            report["authenticated"] = authed
            quota = studio.get("quota") or {}
            windows = quota.get("usageWindows") or []
            features = {
                f.get("action"): {
                    "allowed": f.get("allowed"),
                    "usedRatio": round(float(f.get("usedRatio", 0.0)), 4) if f.get("usedRatio") is not None else None,
                }
                for f in (quota.get("featureQuotas") or [])
                if f.get("action") in {"chat", "deep_research", "report", "mind_map", "audio_overview", "sources_per_notebook"}
            }
            report["quota_summary"] = {
                "tierCode": quota.get("tierCode"),
                "usageWindows": windows,
                "keyFeatures": features,
            }
            if not authed:
                report["next_steps"].append(
                    f'Authenticate Google NotebookLM: `python "{SCRIPT_DIR / "setup_env.py"}" --login`'
                )
        except BridgeError as exc:
            report["error"] = str(exc)
            report["next_steps"].append(
                f'Authenticate Google NotebookLM: `python "{SCRIPT_DIR / "setup_env.py"}" --login`'
            )

    if cfg.mode == "ultra-control-center" and not cfg.official_mcp_ready:
        report["official_mcp_note"] = (
            "Official `gemini-notebook` (`notebook.googleapis.com/mcp`) GCP ADC scope is optional and currently inactive; "
            "`notebook-studio` is authenticated and handles all CRUD + Deep Research + Persona + Studio + Grounded Q&A at $0 API cost."
        )

    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("==============================================================")
        print("  Ultra Notebook Scriptwriter — Setup & Readiness Check")
        print("==============================================================")
        print(f"  Mode                     : {report['mode']}")
        print(f"  Python                   : {report['python_version']}")
        print(f"  Node.js                  : {cfg.node_exe or 'NOT FOUND'}")
        print(f"  Paid API Fallback        : {report['paid_api_fallback']}")
        print(f"  Notebook Studio Ready    : {'YES (Authenticated)' if report['authenticated'] else 'NO'}")
        print(f"  Official GCP MCP Scoped  : {'YES' if report['official_gemini_notebook_mcp_ready'] else 'OPTIONAL (using notebook-studio fallback)'}")
        if report.get("quota_summary"):
            qs = report["quota_summary"]
            print(f"  NotebookLM Tier Code     : {qs.get('tierCode')}")
            for w in qs.get("usageWindows") or []:
                print(f"  Window ({w.get('window'):7s})        : {w.get('remainingPercent')}% remaining (resets {w.get('resetAt')})")
            kf = qs.get("keyFeatures") or {}
            if kf:
                allowed_list = [k for k, v in kf.items() if v.get("allowed")]
                print(f"  Verified Features Active : {', '.join(allowed_list)}")
        if report.get("official_mcp_note"):
            print(f"\n  [NOTE] {report['official_mcp_note']}")
        if report["next_steps"]:
            print("\n  Action Required:")
            for step in report["next_steps"]:
                print(f"    - {step}")
        else:
            print("\n  [READY] Environment is fully configured for NotebookLM script writing!")
        print("==============================================================")

    return 0 if (report["backend_cli_found"] and report["authenticated"]) else 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Setup and verify Ultra Notebook Scriptwriter")
    parser.add_argument("--check", action="store_true", help="Run non-destructive environment and quota check")
    parser.add_argument("--install", action="store_true", help="Install standalone notebook-assistant CLI if needed")
    parser.add_argument("--login", action="store_true", help="Launch interactive Google NotebookLM browser login")
    parser.add_argument(
        "--install-skill",
        nargs="+",
        choices=["antigravity", "claude", "codex", "chatgpt", "cursor", "agents", "all"],
        help="Copy skill into local AI agent skill directories (Antigravity, Claude, ChatGPT/Codex, Cursor, .agents)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output for --check")
    args = parser.parse_args()

    if args.install:
        rc = install_standalone_backend()
        if rc != 0:
            return rc
    if args.install_skill:
        rc = install_skill_to_agents(args.install_skill)
        if rc != 0:
            return rc
    if args.login:
        rc = run_interactive_login()
        if rc != 0:
            return rc
    if args.check or not (args.install or args.login or args.install_skill):
        return run_health_check(as_json=args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
