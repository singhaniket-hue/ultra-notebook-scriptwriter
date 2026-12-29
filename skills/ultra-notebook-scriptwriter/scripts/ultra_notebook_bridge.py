#!/usr/bin/env python3
"""
Ultra Notebook Bridge (`ultra_notebook_bridge.py`)

Unified, zero-paid-API NotebookLM execution layer that integrates seamlessly with:
  1. `/ultra-notebook` (Ultra Control Center):
     - Runs `ultra_route.py --skill ultra-notebook --quality frontier`
     - Enforces `disable_paid_api_fallback: true` (zero paid Gemini/Vertex API calls)
     - Splits Official CRUD (`gemini-notebook` -> `https://notebook.googleapis.com/mcp`
       when ADC carries the `notebook` OAuth scope) vs Studio/Research/Grounded Q&A/Persona
       (`notebook-studio` -> `notebook-assistant` with isolated profile)
     - Falls back cleanly to `notebook-studio` for CRUD when GCP ADC `notebook` scope is not enabled
     - Logs $0 subscription telemetry via `ultra_log_event.py` when present
  2. Portable Standalone Mode (for external GitHub users on Windows, macOS, or Linux):
     - Auto-discovers `notebook-assistant` (via `NOTEBOOK_ASSISTANT_CLI`, `~/.notebook-assistant-cli`,
       local `node_modules`, or global `PATH`) using `NOTEBOOK_ASSISTANT_HOME` or `~/.notebook-assistant`.

Pure Python 3.10+ standard library — zero `pip install` dependencies required.
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any


OFFICIAL_NOTEBOOK_MCP_URL = "https://notebook.googleapis.com/mcp"
OFFICIAL_PROTOCOL_VERSION = "2026-07-28"

REPORT_PRESETS: dict[str, dict[str, str]] = {
    "study_guide": {
        "report_type": "Study Guide",
        "report_description": "Quiz with answer key plus glossary",
        "focus_prompt": (
            "You are a highly capable research assistant and tutor. Create a detailed study guide "
            "designed to review understanding of the sources. Create a quiz with ten short-answer "
            "questions (2-3 sentences each) and include a separate answer key. Suggest five essay "
            "format questions, but do not supply answers. Also conclude with a comprehensive "
            "glossary of key terms with definitions."
        ),
    },
    "briefing_doc": {
        "report_type": "Briefing Doc",
        "report_description": "Key insights and important quotes",
        "focus_prompt": (
            "Create a comprehensive briefing document that synthesizes the main themes and ideas "
            "from the sources. Start with a concise Executive Summary that presents the most "
            "critical takeaways upfront. The body of the document must provide a detailed and "
            "thorough examination of the main themes, evidence, and conclusions found in the "
            "sources. This analysis should be structured logically with headings and bullet points "
            "to ensure clarity. The tone must be objective and incisive."
        ),
    },
}


class BridgeError(RuntimeError):
    """Raised when a NotebookLM bridge operation fails."""


@dataclass
class BridgeConfig:
    mode: str  # "ultra-control-center" | "standalone"
    ucc_root: str | None
    ucc_python: str | None
    node_exe: str | None
    notebook_assistant_cli: list[str] | None
    notebook_assistant_home: str | None
    official_mcp_ready: bool
    gcloud_exe: str | None
    gcp_project: str | None
    paid_api_fallback: str = "DISABLED"


def _find_node_exe() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    if platform.system() == "Windows":
        candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs" / "node.exe",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
    return None


def _find_gcloud_exe() -> str | None:
    found = shutil.which("gcloud")
    if found:
        return found
    if platform.system() == "Windows":
        candidates = [
            Path.home() / "AppData" / "Local" / "Google" / "Cloud SDK" / "google-cloud-sdk" / "bin" / "gcloud.cmd",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Google"
            / "Cloud SDK"
            / "google-cloud-sdk"
            / "bin"
            / "gcloud.cmd",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
    return None


def _find_ucc_root() -> Path | None:
    env_root = os.environ.get("ULTRA_CONTROL_CENTER_ROOT")
    if env_root:
        p = Path(env_root).expanduser().resolve()
        if (p / "scripts" / "ultra_route.py").is_file():
            return p
    default_ucc = Path.home() / ".gemini" / "antigravity" / "scratch" / "ultra-control-center"
    if (default_ucc / "scripts" / "ultra_route.py").is_file():
        return default_ucc
    return None


def _find_ucc_python(ucc_root: Path) -> str:
    if platform.system() == "Windows":
        venv_py = ucc_root / ".venv" / "Scripts" / "python.exe"
    else:
        venv_py = ucc_root / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def _parse_json_from_output(raw: str) -> Any:
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Locate first '{' or '[' in case stderr/warnings leaked before JSON
    for start_char, end_char in (("{", "}"), ("[", "]")):
        first = text.find(start_char)
        last = text.rfind(end_char)
        if first != -1 and last != -1 and last > first:
            candidate = text[first : last + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue
    raise BridgeError(f"Failed to parse JSON output from command:\n{text[:1000]}")


def discover_bridge_config() -> BridgeConfig:
    node_exe = _find_node_exe()
    gcloud_exe = _find_gcloud_exe()
    ucc_root = _find_ucc_root()
    ucc_python: str | None = None
    official_mcp_ready = False
    gcp_project = os.environ.get("GOOGLE_CLOUD_PROJECT")

    na_cli: list[str] | None = None
    na_home: str | None = os.environ.get("NOTEBOOK_ASSISTANT_HOME")

    # 1. Explicit env override for notebook-assistant JS or binary
    explicit_cli = os.environ.get("NOTEBOOK_ASSISTANT_CLI")
    if explicit_cli:
        p = Path(explicit_cli).expanduser()
        if p.is_file():
            if p.suffix.lower() == ".js":
                if not node_exe:
                    raise BridgeError("NOTEBOOK_ASSISTANT_CLI points to a .js file, but Node.js was not found.")
                na_cli = [node_exe, str(p)]
            else:
                na_cli = [str(p)]

    # 2. Ultra Control Center (`/ultra-notebook`) discovery
    mode = "standalone"
    if ucc_root is not None:
        mode = "ultra-control-center"
        ucc_python = _find_ucc_python(ucc_root)
        ucc_na_js = ucc_root / "vendor" / "node_mcp" / "node_modules" / "notebook-assistant" / "dist" / "index.js"
        if na_cli is None and node_exe and ucc_na_js.is_file():
            na_cli = [node_exe, str(ucc_na_js)]
        ucc_profile = Path.home() / ".ultra-control-center" / "profiles" / "notebook-studio"
        if not na_home and ucc_profile.is_dir():
            na_home = str(ucc_profile)

        # Readmcp config for GOOGLE_CLOUD_PROJECT if not in env
        if not gcp_project:
            mcp_cfg_path = ucc_root / ".agents" / "mcp_config.json"
            if mcp_cfg_path.is_file():
                try:
                    mcp_cfg = json.loads(mcp_cfg_path.read_text(encoding="utf-8"))
                    gcp_project = (
                        mcp_cfg.get("mcpServers", {})
                        .get("gemini-notebook", {})
                        .get("env", {})
                        .get("GOOGLE_CLOUD_PROJECT")
                    )
                except Exception:
                    pass

        # Run ultra_route.py to inspect official gemini-notebook vs notebook-studio readiness
        route_script = ucc_root / "scripts" / "ultra_route.py"
        if route_script.is_file():
            try:
                proc = subprocess.run(
                    [ucc_python, str(route_script), "--skill", "ultra-notebook", "--quality", "frontier"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                )
                if proc.returncode == 0:
                    route_data = _parse_json_from_output(proc.stdout)
                    for item in route_data.get("ranked_pipeline", []):
                        if item.get("server") == "gemini-notebook" and item.get("authenticated_ready") is True:
                            official_mcp_ready = True
            except Exception:
                pass

    # 3. Portable standalone discovery for GitHub installations
    if na_cli is None:
        installed_js = (
            Path.home()
            / ".notebook-assistant-cli"
            / "node_modules"
            / "notebook-assistant"
            / "dist"
            / "index.js"
        )
        local_js = Path.cwd() / "node_modules" / "notebook-assistant" / "dist" / "index.js"
        global_bin = shutil.which("notebook-assistant")

        if node_exe and installed_js.is_file():
            na_cli = [node_exe, str(installed_js)]
        elif node_exe and local_js.is_file():
            na_cli = [node_exe, str(local_js)]
        elif global_bin:
            na_cli = [global_bin]

    if not na_home:
        default_home = Path.home() / ".notebook-assistant"
        na_home = str(default_home)

    return BridgeConfig(
        mode=mode,
        ucc_root=str(ucc_root) if ucc_root else None,
        ucc_python=ucc_python,
        node_exe=node_exe,
        notebook_assistant_cli=na_cli,
        notebook_assistant_home=na_home,
        official_mcp_ready=official_mcp_ready,
        gcloud_exe=gcloud_exe,
        gcp_project=gcp_project,
        paid_api_fallback="DISABLED",
    )


class UltraNotebookBridge:
    """
    Executes `/ultra-notebook` operations across Official `gemini-notebook` (when scoped)
    and `notebook-studio` (`notebook-assistant`), with zero paid API fallback.
    """

    def __init__(self, config: BridgeConfig | None = None, account_index: int | None = None):
        self.config = config or discover_bridge_config()
        self.account_index = account_index

    def _base_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["ULTRA_PAID_API_FALLBACK"] = "disabled"
        if self.config.notebook_assistant_home:
            env["NOTEBOOK_ASSISTANT_HOME"] = self.config.notebook_assistant_home
        if self.account_index is not None:
            env["NOTEBOOK_ACCOUNT_INDEX"] = str(self.account_index)
        return env

    def _run_na(self, args: list[str], timeout: int = 300, expect_json: bool = True) -> Any:
        if not self.config.notebook_assistant_cli:
            raise BridgeError(
                "notebook-assistant backend is not installed. Run `python scripts/setup_env.py --install` first."
            )
        cmd = list(self.config.notebook_assistant_cli)
        if self.account_index is not None:
            cmd.extend(["--account", str(self.account_index)])
        cmd.extend(args)
        if expect_json and "--json" not in cmd:
            cmd.append("--json")

        proc = subprocess.run(
            cmd,
            env=self._base_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "").strip()
            raise BridgeError(f"notebook-studio command failed (exit {proc.returncode}): {err_msg}")
        if expect_json:
            return _parse_json_from_output(proc.stdout)
        return proc.stdout

    def _call_official_mcp(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
        """
        Calls Official `https://notebook.googleapis.com/mcp` for sanctioned CRUD
        when `gemini-notebook` ADC has the `notebook` OAuth scope. Returns None if
        unconfigured/unscoped so caller falls back cleanly to `notebook-studio`.
        """
        if not self.config.official_mcp_ready or not self.config.gcloud_exe or not self.config.gcp_project:
            return None
        try:
            tok_proc = subprocess.run(
                [self.config.gcloud_exe, "auth", "application-default", "print-access-token"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
            )
            if tok_proc.returncode != 0:
                return None
            token = tok_proc.stdout.strip()
            if not token:
                return None

            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments,
                    "_meta": {"io.modelcontextprotocol/protocolVersion": OFFICIAL_PROTOCOL_VERSION},
                },
            }
            req = urllib.request.Request(
                OFFICIAL_NOTEBOOK_MCP_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {token}",
                    "x-goog-user-project": self.config.gcp_project,
                    "Content-Type": "application/json",
                    "MCP-Protocol-Version": OFFICIAL_PROTOCOL_VERSION,
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            result = body.get("result", {})
            if result.get("isError"):
                return None
            content_items = result.get("content", [])
            if content_items and isinstance(content_items[0], dict) and "text" in content_items[0]:
                return json.loads(content_items[0]["text"])
            return result
        except Exception:
            return None

    def log_telemetry(self, tool_name: str, amount: int = 1, unit: str = "queries", server: str = "notebook-studio") -> None:
        if not self.config.ucc_root or not self.config.ucc_python:
            return
        log_script = Path(self.config.ucc_root) / "scripts" / "ultra_log_event.py"
        if not log_script.is_file():
            return
        try:
            subprocess.run(
                [
                    self.config.ucc_python,
                    str(log_script),
                    "--service",
                    "notebook",
                    "--server",
                    server,
                    "--tool",
                    tool_name,
                    "--kind",
                    "estimated",
                    "--amount",
                    str(amount),
                    "--unit",
                    unit,
                ],
                capture_output=True,
                timeout=10,
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Pre-Flight & Routing
    # ------------------------------------------------------------------
    def route_and_status(self, include_quota: bool = True) -> dict[str, Any]:
        route_plan: dict[str, Any] | None = None
        if self.config.ucc_root and self.config.ucc_python:
            route_script = Path(self.config.ucc_root) / "scripts" / "ultra_route.py"
            if route_script.is_file():
                proc = subprocess.run(
                    [self.config.ucc_python, str(route_script), "--skill", "ultra-notebook", "--quality", "frontier"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                )
                if proc.returncode == 0:
                    route_plan = _parse_json_from_output(proc.stdout)

        args = ["status"]
        if include_quota:
            args.append("--quota")
        studio_status = self._run_na(args, timeout=45, expect_json=True)
        return {
            "bridge_config": asdict(self.config),
            "ultra_route": route_plan,
            "studio_status": studio_status,
            "authenticated": bool(studio_status.get("authenticated")),
            "paid_api_fallback": "DISABLED",
        }

    # ------------------------------------------------------------------
    # Notebook & Source CRUD (Official gemini-notebook preferred -> notebook-studio fallback)
    # ------------------------------------------------------------------
    def list_notebooks(self) -> list[dict[str, Any]]:
        official = self._call_official_mcp("list_notebooks", {"pageSize": 50})
        if official and "notebooks" in official:
            self.log_telemetry("list_notebooks", server="gemini-notebook")
            return official["notebooks"]
        res = self._run_na(["notebooks", "list"], timeout=60, expect_json=True)
        self.log_telemetry("list_notebooks", server="notebook-studio")
        if isinstance(res, dict) and "notebooks" in res:
            return res["notebooks"]
        return res if isinstance(res, list) else []

    def create_notebook(self, title: str, alias: str | None = None) -> dict[str, Any]:
        official = self._call_official_mcp("create_notebook", {"notebook": {"displayName": title}})
        if official and "name" in official:
            nb_id = official["name"].split("/")[-1]
            self.log_telemetry("create_notebook", server="gemini-notebook")
            return {"notebookId": nb_id, "title": official.get("displayName", title), "backend": "gemini-notebook"}

        args = ["notebooks", "create", title]
        if alias:
            args.extend(["--alias", alias])
        res = self._run_na(args, timeout=60, expect_json=True)
        self.log_telemetry("create_notebook", server="notebook-studio")
        nb_id = res.get("notebookId") or res.get("id")
        if not nb_id:
            raise BridgeError(f"Could not extract notebookId from create response: {res}")
        return {"notebookId": nb_id, "title": res.get("title", title), "backend": "notebook-studio"}

    def rename_notebook(self, notebook_id: str, new_title: str) -> dict[str, Any]:
        official = self._call_official_mcp(
            "update_notebook",
            {
                "notebook": {"name": f"notebooks/{notebook_id}", "displayName": new_title},
                "updateMask": "displayName",
            },
        )
        if official and "name" in official:
            self.log_telemetry("update_notebook", server="gemini-notebook")
            return {"notebookId": notebook_id, "title": new_title, "backend": "gemini-notebook"}

        self._run_na(["notebooks", "rename", notebook_id, new_title], timeout=60, expect_json=True)
        self.log_telemetry("rename_notebook", server="notebook-studio")
        return {"notebookId": notebook_id, "title": new_title, "backend": "notebook-studio"}

    def find_notebook_by_title(self, title: str) -> dict[str, Any] | None:
        target = title.strip().lower()
        for nb in self.list_notebooks():
            nb_title = (nb.get("title") or nb.get("displayName") or "").strip()
            if nb_title.lower() == target:
                nb_id = nb.get("id") or (nb.get("name", "").split("/")[-1] if nb.get("name") else None)
                if nb_id:
                    return {"notebookId": nb_id, "title": nb_title, "sourceCount": nb.get("sourceCount")}
        return None

    def get_notebook(self, notebook_id: str) -> dict[str, Any]:
        res = self._run_na(["notebooks", "get", notebook_id], timeout=60, expect_json=True)
        return res

    def add_source_url(self, notebook_id: str, url: str) -> dict[str, Any]:
        official = self._call_official_mcp(
            "create_source",
            {
                "parent": f"notebooks/{notebook_id}",
                "source": {"webContent": {"url": url}},
            },
        )
        if official and "name" in official:
            self.log_telemetry("create_source", server="gemini-notebook")
            return {"notebookId": notebook_id, "sourceId": official["name"].split("/")[-1], "backend": "gemini-notebook"}

        res = self._run_na(["sources", "add-url", notebook_id, url], timeout=120, expect_json=True)
        self.log_telemetry("add_source_url", server="notebook-studio")
        return res

    def add_source_text(self, notebook_id: str, title: str, content: str) -> dict[str, Any]:
        official = self._call_official_mcp(
            "create_source",
            {
                "parent": f"notebooks/{notebook_id}",
                "source": {
                    "displayName": title,
                    "mimeType": "text/markdown",
                    "textContent": {"content": content},
                },
            },
        )
        if official and "name" in official:
            self.log_telemetry("create_source", server="gemini-notebook")
            return {"notebookId": notebook_id, "sourceId": official["name"].split("/")[-1], "backend": "gemini-notebook"}

        res = self._run_na(["sources", "add-text", notebook_id, title, content], timeout=120, expect_json=True)
        self.log_telemetry("add_source_text", server="notebook-studio")
        return res

    def add_source_file(self, notebook_id: str, file_path: str | Path) -> dict[str, Any]:
        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise BridgeError(f"Source file not found: {path}")

        if self.config.official_mcp_ready and path.stat().st_size <= 1_048_576:
            mime_type, _ = mimetypes.guess_type(str(path))
            if path.suffix.lower() == ".md":
                mime_type = "text/markdown"
            elif not mime_type:
                mime_type = "text/plain"
            b64 = base64.b64encode(path.read_bytes()).decode("ascii")
            official = self._call_official_mcp(
                "upload_source",
                {
                    "parent": f"notebooks/{notebook_id}",
                    "displayName": path.name,
                    "mimeType": mime_type,
                    "content": b64,
                },
            )
            if official and "name" in official:
                self.log_telemetry("upload_source", server="gemini-notebook")
                return {
                    "notebookId": notebook_id,
                    "sourceId": official["name"].split("/")[-1],
                    "backend": "gemini-notebook",
                }

        res = self._run_na(["sources", "add-file", notebook_id, str(path)], timeout=180, expect_json=True)
        self.log_telemetry("add_source_file", server="notebook-studio")
        return res

    # ------------------------------------------------------------------
    # Deep / Fast Research (`notebook-studio`)
    # ------------------------------------------------------------------
    def research_start(
        self,
        notebook_id: str,
        query: str,
        mode: str = "deep",
        source: str = "web",
        wait: bool = True,
        auto_import: bool = False,
        include_summary: bool = True,
        chunk_size: int = 10,
        max_sources: int = 40,
        json_out: str | Path | None = None,
        report_out: str | Path | None = None,
        timeout: int = 900,
    ) -> dict[str, Any]:
        dist_dir = self._resolve_na_dist_dir()
        helper_mjs = Path(__file__).resolve().parent / "deep_research_helper.mjs"

        if wait and self.config.node_exe and dist_dir is not None and helper_mjs.is_file():
            cmd = [
                self.config.node_exe,
                str(helper_mjs),
                "--distDir",
                str(dist_dir),
                "--notebook",
                notebook_id,
                "--query",
                query,
                "--mode",
                mode,
                "--source",
                source,
                "--autoImport",
                "true" if auto_import else "false",
                "--includeSummary",
                "true" if include_summary else "false",
                "--chunkSize",
                str(chunk_size),
                "--maxSources",
                str(max_sources),
                "--account",
                str(self.account_index or 0),
                "--timeoutMs",
                str(timeout * 1000),
            ]
            if json_out:
                cmd.extend(["--jsonOut", str(Path(json_out).expanduser().resolve())])
            if report_out:
                cmd.extend(["--reportOut", str(Path(report_out).expanduser().resolve())])

            proc = subprocess.run(
                cmd,
                env=self._base_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout + 45,
            )
            if proc.stderr:
                for ln in proc.stderr.strip().splitlines():
                    print(ln, file=sys.stderr, flush=True)
            if proc.returncode != 0:
                err_msg = (proc.stderr or proc.stdout or "").strip()
                raise BridgeError(f"NotebookLM {mode} research failed: {err_msg}")
            res = _parse_json_from_output(proc.stdout)
            self.log_telemetry(f"research_{mode}", server="notebook-studio")
            return res

        args = ["research", "start", notebook_id, query, "--mode", mode, "--source", source]
        if wait:
            args.append("--wait")
        if auto_import:
            args.append("--auto-import")
        res = self._run_na(args, timeout=timeout, expect_json=True)
        self.log_telemetry(f"research_{mode}", server="notebook-studio")
        return res

    def research_poll(self, notebook_id: str) -> dict[str, Any]:
        return self._run_na(["research", "poll", notebook_id], timeout=60, expect_json=True)

    def research_import(
        self,
        notebook_id: str,
        task_id: str,
        sources: list[dict[str, Any]],
        include_summary: bool = True,
    ) -> Any:
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
            json.dump(sources, tf, ensure_ascii=False, indent=2)
            tmp_path = tf.name
        try:
            args = ["research", "import", notebook_id, task_id, "--file", tmp_path]
            if include_summary:
                args.append("--include-summary")
            res = self._run_na(args, timeout=180, expect_json=True)
            self.log_telemetry("research_import", server="notebook-studio")
            return res
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # ------------------------------------------------------------------
    # Chat Persona Configuration (`Step 4.5` & `Step 11`)
    # ------------------------------------------------------------------
    def configure_persona(self, notebook_id: str, persona_prompt: str, response_length: str = "longer") -> dict[str, Any]:
        clean_prompt = " ".join(persona_prompt.replace("\r\n", "\n").split())
        res = self._run_na(
            [
                "chat",
                "configure",
                notebook_id,
                "--goal",
                "custom",
                "--prompt",
                clean_prompt,
                "--length",
                response_length,
            ],
            timeout=60,
            expect_json=True,
        )
        return res

    def reset_persona(self, notebook_id: str) -> dict[str, Any]:
        return self._run_na(
            ["chat", "configure", notebook_id, "--goal", "default", "--length", "default"],
            timeout=60,
            expect_json=True,
        )

    # ------------------------------------------------------------------
    # Grounded Source Q&A (`Run-Ask` replacement with structured retries)
    # ------------------------------------------------------------------
    def ask(
        self,
        notebook_id: str,
        question: str,
        continue_last: bool = False,
        conversation_id: str | None = None,
        source_ids: list[str] | None = None,
        retries: int = 3,
        retry_delay: int = 12,
        timeout: int = 360,
    ) -> dict[str, Any]:
        dist_dir = self._resolve_na_dist_dir()
        helper_mjs = Path(__file__).resolve().parent / "query_helper.mjs"
        use_helper = bool(self.config.node_exe and dist_dir is not None and helper_mjs.is_file())

        args = ["ask", notebook_id, question]
        if continue_last:
            args.append("--continue")
        if conversation_id:
            args.extend(["--conversation", conversation_id])
        if source_ids:
            args.extend(["--source", *source_ids])

        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                if use_helper:
                    assert self.config.node_exe is not None
                    cmd = [
                        self.config.node_exe,
                        str(helper_mjs),
                        "--distDir",
                        str(dist_dir),
                        "--notebook",
                        notebook_id,
                        "--question",
                        question,
                        "--account",
                        str(self.account_index or 0),
                        "--timeoutMs",
                        str(timeout * 1000),
                    ]
                    if continue_last:
                        cmd.extend(["--continueLast", "true"])
                    if conversation_id:
                        cmd.extend(["--conversation", conversation_id])
                    if source_ids:
                        cmd.extend(["--source", *source_ids])

                    proc = subprocess.run(
                        cmd,
                        env=self._base_env(),
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=timeout + 30,
                    )
                    if proc.returncode != 0:
                        err_msg = (proc.stderr or proc.stdout or "").strip()
                        raise BridgeError(f"notebook-studio query failed (exit {proc.returncode}): {err_msg}")
                    res = _parse_json_from_output(proc.stdout)
                else:
                    res = self._run_na(args, timeout=timeout, expect_json=True)

                self.log_telemetry("notebook_query", server="notebook-studio")
                answer = (res.get("answer") or "").strip()
                if answer and answer != "No answer received.":
                    return res
                last_err = BridgeError("NotebookLM returned an empty answer.")
            except Exception as exc:
                last_err = exc
                if "session expired" in str(exc).lower() or "http 401" in str(exc).lower() or "http 403" in str(exc).lower():
                    try:
                        self._run_na(["auth", "rotate"], timeout=30, expect_json=True)
                    except Exception:
                        pass
            if attempt < retries:
                wait_s = retry_delay * attempt
                print(f"  [WARN] Ask attempt {attempt}/{retries} failed ({last_err}). Retrying in {wait_s}s...", file=sys.stderr)
                time.sleep(wait_s)

        raise BridgeError(f"All {retries} grounded query attempts failed: {last_err}")

    # ------------------------------------------------------------------
    # NotebookLM Studio Deliverables (`Step 6` & `Step 7`)
    # ------------------------------------------------------------------
    def _resolve_na_dist_dir(self) -> Path | None:
        if not self.config.notebook_assistant_cli:
            return None
        for token in reversed(self.config.notebook_assistant_cli):
            p = Path(token)
            if p.suffix.lower() == ".js" and p.is_file():
                for candidate in (p.parent / "core", p.parent, p.parent.parent / "core", p.parent.parent):
                    if (candidate / "client.js").is_file():
                        return candidate
        return None

    def generate_report(
        self,
        notebook_id: str,
        preset: str,
        output_path: str | Path,
        timeout: int = 600,
    ) -> dict[str, Any]:
        if preset not in REPORT_PRESETS:
            raise BridgeError(f"Unknown report preset '{preset}'. Expected one of: {list(REPORT_PRESETS)}")
        spec = REPORT_PRESETS[preset]
        out = Path(output_path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)

        dist_dir = self._resolve_na_dist_dir()
        helper_mjs = Path(__file__).resolve().parent / "studio_report_helper.mjs"
        if self.config.node_exe and dist_dir is not None and helper_mjs.is_file():
            cmd = [
                self.config.node_exe,
                str(helper_mjs),
                "--distDir",
                str(dist_dir),
                "--notebook",
                notebook_id,
                "--title",
                spec["report_type"],
                "--description",
                spec["report_description"],
                "--prompt",
                spec["focus_prompt"],
                "--output",
                str(out),
                "--account",
                str(self.account_index or 0),
                "--timeoutMs",
                str(timeout * 1000),
            ]
            proc = subprocess.run(
                cmd,
                env=self._base_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout + 30,
            )
            if proc.returncode != 0:
                err_msg = (proc.stderr or proc.stdout or "").strip()
                raise BridgeError(f"Studio report generation failed: {err_msg}")
            res = _parse_json_from_output(proc.stdout)
            self.log_telemetry(f"studio_report_{preset}", server="notebook-studio")
            return res

        res = self._run_na(
            [
                "studio",
                "create",
                notebook_id,
                "report",
                "--report-type",
                spec["report_type"],
                "--report-description",
                spec["report_description"],
                "--focus",
                spec["focus_prompt"],
                "--save",
                "-o",
                str(out),
            ],
            timeout=timeout,
            expect_json=True,
        )
        if not out.is_file() and isinstance(res, dict) and res.get("content"):
            out.write_text(str(res["content"]), encoding="utf-8")
        self.log_telemetry(f"studio_report_{preset}", server="notebook-studio")
        return res

    def generate_mindmap(
        self,
        notebook_id: str,
        output_path: str | Path,
        title: str | None = None,
        timeout: int = 300,
    ) -> dict[str, Any]:
        out = Path(output_path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        args = ["studio", "create", notebook_id, "mind_map", "--save", "-o", str(out)]
        if title:
            args.extend(["--title", title])
        res = self._run_na(args, timeout=timeout, expect_json=True)
        if not out.is_file() and isinstance(res, dict) and res.get("mindMapJson"):
            raw_mm = res["mindMapJson"]
            if isinstance(raw_mm, str):
                try:
                    parsed = json.loads(raw_mm)
                    out.write_text(json.dumps(parsed, indent=2, ensure_ascii=False), encoding="utf-8")
                except json.JSONDecodeError:
                    out.write_text(raw_mm, encoding="utf-8")
            else:
                out.write_text(json.dumps(raw_mm, indent=2, ensure_ascii=False), encoding="utf-8")
        self.log_telemetry("studio_mind_map", server="notebook-studio")
        return res

    def generate_audio(
        self,
        notebook_id: str,
        focus_prompt: str,
        output_path: str | Path,
        audio_format: str = "deep_dive",
        audio_length: str = "default",
        timeout: int = 1200,
    ) -> dict[str, Any]:
        out = Path(output_path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        res = self._run_na(
            [
                "studio",
                "create",
                notebook_id,
                "audio",
                "--audio-format",
                audio_format,
                "--audio-length",
                audio_length,
                "--focus",
                focus_prompt,
                "--save",
                "-o",
                str(out),
            ],
            timeout=timeout,
            expect_json=True,
        )
        self.log_telemetry("studio_audio_overview", server="notebook-studio")
        return res


def _build_cli() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ultra Notebook Bridge CLI")
    p.add_argument("--account", type=int, default=None, help="Optional Google account index")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Check /ultra-notebook routing, auth status, and live NotebookLM quota")
    sub.add_parser("list-notebooks", help="List accessible NotebookLM notebooks")

    c_nb = sub.add_parser("create-notebook", help="Create a new notebook")
    c_nb.add_argument("--title", required=True)
    c_nb.add_argument("--alias", default=None)

    g_nb = sub.add_parser("get-notebook", help="Inspect a notebook and its sources")
    g_nb.add_argument("--notebook", required=True)

    a_url = sub.add_parser("add-url", help="Add a web URL or YouTube link source")
    a_url.add_argument("--notebook", required=True)
    a_url.add_argument("--url", required=True)

    a_file = sub.add_parser("add-file", help="Add a local file source (.md, .txt, .pdf, .docx, etc.)")
    a_file.add_argument("--notebook", required=True)
    a_file.add_argument("--file", required=True)

    a_txt = sub.add_parser("add-text", help="Add inline text/markdown as a source")
    a_txt.add_argument("--notebook", required=True)
    a_txt.add_argument("--title", required=True)
    a_txt.add_argument("--content", required=True)

    r_start = sub.add_parser("research-start", help="Start Fast or Deep Research")
    r_start.add_argument("--notebook", required=True)
    r_start.add_argument("--query", required=True)
    r_start.add_argument("--mode", choices=["fast", "deep"], default="deep")
    r_start.add_argument("--source", choices=["web", "drive"], default="web")
    r_start.add_argument("--no-wait", action="store_true")
    r_start.add_argument("--auto-import", action="store_true")

    r_poll = sub.add_parser("research-poll", help="Poll research status and discovered sources")
    r_poll.add_argument("--notebook", required=True)

    p_cfg = sub.add_parser("configure-persona", help="Set custom chat persona and response length")
    p_cfg.add_argument("--notebook", required=True)
    p_cfg.add_argument("--prompt", required=True)
    p_cfg.add_argument("--length", choices=["default", "longer", "shorter"], default="longer")

    p_rst = sub.add_parser("reset-persona", help="Reset chat persona to default")
    p_rst.add_argument("--notebook", required=True)

    ask_p = sub.add_parser("ask", help="Ask a citation-grounded question against notebook sources")
    ask_p.add_argument("--notebook", required=True)
    ask_p.add_argument("--query", required=True)
    ask_p.add_argument("--continue-last", action="store_true")

    s_rep = sub.add_parser("studio-report", help="Generate and download Study Guide or Briefing Doc")
    s_rep.add_argument("--notebook", required=True)
    s_rep.add_argument("--preset", choices=["study_guide", "briefing_doc"], required=True)
    s_rep.add_argument("--output", required=True)

    s_mm = sub.add_parser("studio-mindmap", help="Generate and download Mind Map JSON")
    s_mm.add_argument("--notebook", required=True)
    s_mm.add_argument("--output", required=True)
    s_mm.add_argument("--title", default=None)

    s_aud = sub.add_parser("studio-audio", help="Generate and download Audio Overview MP3")
    s_aud.add_argument("--notebook", required=True)
    s_aud.add_argument("--focus", required=True)
    s_aud.add_argument("--output", required=True)
    s_aud.add_argument("--format", choices=["deep_dive", "brief", "critique", "debate"], default="deep_dive")

    return p


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    args = _build_cli().parse_args()
    bridge = UltraNotebookBridge(account_index=args.account)

    if args.cmd == "status":
        out = bridge.route_and_status(include_quota=True)
    elif args.cmd == "list-notebooks":
        out = bridge.list_notebooks()
    elif args.cmd == "create-notebook":
        out = bridge.create_notebook(args.title, alias=args.alias)
    elif args.cmd == "get-notebook":
        out = bridge.get_notebook(args.notebook)
    elif args.cmd == "add-url":
        out = bridge.add_source_url(args.notebook, args.url)
    elif args.cmd == "add-file":
        out = bridge.add_source_file(args.notebook, args.file)
    elif args.cmd == "add-text":
        out = bridge.add_source_text(args.notebook, args.title, args.content)
    elif args.cmd == "research-start":
        out = bridge.research_start(
            args.notebook,
            args.query,
            mode=args.mode,
            source=args.source,
            wait=not args.no_wait,
            auto_import=args.auto_import,
        )
    elif args.cmd == "research-poll":
        out = bridge.research_poll(args.notebook)
    elif args.cmd == "configure-persona":
        out = bridge.configure_persona(args.notebook, args.prompt, response_length=args.length)
    elif args.cmd == "reset-persona":
        out = bridge.reset_persona(args.notebook)
    elif args.cmd == "ask":
        out = bridge.ask(args.notebook, args.query, continue_last=args.continue_last)
    elif args.cmd == "studio-report":
        out = bridge.generate_report(args.notebook, args.preset, args.output)
    elif args.cmd == "studio-mindmap":
        out = bridge.generate_mindmap(args.notebook, args.output, title=args.title)
    elif args.cmd == "studio-audio":
        out = bridge.generate_audio(args.notebook, args.focus, args.output, audio_format=args.format)
    else:
        raise BridgeError(f"Unhandled command: {args.cmd}")

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BridgeError as err:
        print(json.dumps({"error": str(err)}, indent=2, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
