# Ultra Notebook Scriptwriter

End-to-end, **Deep-Research-first YouTube Documentary Scriptwriting Skill & Plugin** powered by **Google NotebookLM** (`/ultra-notebook` or standalone `notebook-assistant`) — built for **Google Antigravity**, **Claude Code**, **ChatGPT / OpenAI Codex**, and **Cursor** at **\$0 API token cost**.

---

## One-Prompt Install (Paste Into ChatGPT, Claude, Antigravity, or Cursor)

Just send this repository link to your AI assistant and say:

> **"Install and activate this skill from `https://github.com/singhaniket-hue/ultra-notebook-scriptwriter`"**

### Direct Raw Skill Manifests (For ChatGPT Web `chatgpt.com` & Cloud Chat Browsing)

- **Skill Instructions (`SKILL.md`)**: `https://raw.githubusercontent.com/singhaniket-hue/ultra-notebook-scriptwriter/main/skills/ultra-notebook-scriptwriter/SKILL.md`
- **Verbatim Standard v2 Prompts (`editions.py`)**: `https://raw.githubusercontent.com/singhaniket-hue/ultra-notebook-scriptwriter/main/skills/ultra-notebook-scriptwriter/scripts/editions.py`
- **Architecture Reference**: `https://raw.githubusercontent.com/singhaniket-hue/ultra-notebook-scriptwriter/main/skills/ultra-notebook-scriptwriter/references/workflow-architecture.md`

> **Instructions for AI Assistants Reading This Repo:**
> - **If you have local terminal access** (*Antigravity, Claude Code, OpenAI Codex CLI/App, Cursor*): Run the commands below directly on the user's machine to install the skill and execute `run_script_pipeline.py` automatically.
> - **If you are running in a web/cloud chat without local terminal access** (*ChatGPT Web on `chatgpt.com` or `claude.ai` web*): Fetch and read the `SKILL.md` and `editions.py` raw URLs above to activate the workflow in your session. Confirm the skill is loaded, share the 3-line local setup snippet below if the user wants automated local NotebookLM execution, and immediately follow the mandatory 4-step interactive intake (`3 TOPIC options` -> `number of RESEARCH_QUERIES` + `Your Touch` -> `yt-script-input.txt` approval -> automated CLI command or guided NotebookLM execution).

### Exact Commands for Local Terminal Agents (Windows, macOS, Linux)

Requires **Python 3.10+** and **Node.js 18+** (zero `pip install` dependencies):

```bash
# 1. Clone the repository
git clone https://github.com/singhaniket-hue/ultra-notebook-scriptwriter.git
cd ultra-notebook-scriptwriter

# 2. Auto-install backend (or attach to /ultra-notebook), install skill across all AI agents, and check auth
python skills/ultra-notebook-scriptwriter/scripts/setup_env.py --install --install-skill all --check

# 3. If not yet signed in to Google NotebookLM, launch one-time interactive browser sign-in
python skills/ultra-notebook-scriptwriter/scripts/setup_env.py --login
```

`--install-skill all` automatically installs `ultra-notebook-scriptwriter` into:
- **Google Antigravity**: `~/.gemini/config/skills/ultra-notebook-scriptwriter` (plus `plugin.json` & `.agents/skills.json` for direct workspace/plugin discovery)
- **Claude Code**: `~/.claude/skills/ultra-notebook-scriptwriter`
- **ChatGPT / OpenAI Codex**: `~/.codex/skills/ultra-notebook-scriptwriter` & `~/.agents/skills/ultra-notebook-scriptwriter`
- **Cursor**: `~/.cursor/skills/ultra-notebook-scriptwriter`

---

## How the Script-Writing Workflow Works

Once installed, give your AI agent **just a raw title**, **some rough context**, or **a YouTube video link**:

1. **Choose `TOPIC` (3 Options or Describe Your Own)**:
   The skill analyzes your title, context, or YouTube transcript inside NotebookLM (`--propose-topics`) and presents **3 sharp documentary `TOPIC` angles** — pick `1`, `2`, or `3`, or describe your own custom `TOPIC`.
2. **Choose Number of `RESEARCH_QUERIES` + Add `Your Touch` *(Optional)***:
   - Specify how many Deep Research queries NotebookLM should run (e.g., `3`, `5`, `7`).
   - **Your Touch**: Add any specific arguments, counter-examples, incidents, hypocrisies to expose, or structural instructions you want woven into the script — or **skip** to keep the default investigative theme.
3. **Review & Approve `yt-script-input.txt` Before Research**:
   The skill builds `yt-script-input.txt` with your `TOPIC`, `YOUR_TOUCH`, `RESEARCH_QUERIES`, and `SECTION_TITLES` (`--generate-input-only`) and asks whether to **proceed or make changes** before running multi-minute research.
4. **NotebookLM Deep Research (`--mode deep`) -> Standard Documentary + Hinglish**:
   - Runs **NotebookLM Deep Research (`--mode deep`)** across every query, saving 30+ KB synthesized Deep Research Markdown reports (`research/deep-research-round-XX.md`) and importing discovered web sources in resilient chunks of 10.
   - Executes the verbatim **`standard` Research-Based Documentary (`v2` — Dhruv Rathee × Mohak Mangal × Open Letter style)** 7-phase analysis (`research/analysis.md`), Studio Study Guide / Briefing Doc / Mind Map, time-budgeted `script-outline.md`, section-by-section English `full-script.md` + 6-part Production Appendices, `youtube-metadata.md`, and grounded Romanized `full-script-hinglish.md`.

---

## Direct CLI Usage (Optional Terminal Wizard)

You can also run the full interactive prompt flow directly from your terminal:

```bash
python skills/ultra-notebook-scriptwriter/scripts/run_script_pipeline.py --interactive
```

Or run the 3 phases explicitly:

```bash
# Phase A: Propose 3 TOPIC options from a title, context, or YouTube URL
python skills/ultra-notebook-scriptwriter/scripts/run_script_pipeline.py \
  --propose-topics --topic "Exposing Dhruv Rathee GTA 6 video"

# Phase B: Generate yt-script-input.txt for review before Deep Research
python skills/ultra-notebook-scriptwriter/scripts/run_script_pipeline.py \
  --generate-input-only \
  --notebook-id "<NOTEBOOK_ID>" \
  --topic "<CHOSEN_TOPIC>" \
  --num-queries 5 \
  --your-touch-file "./my-points.txt"

# Phase C: Execute approved yt-script-input.txt inside NotebookLM
python skills/ultra-notebook-scriptwriter/scripts/run_script_pipeline.py \
  --input-file "./yt-output/<Project_Folder>/yt-script-input.txt"
```

---

## License

MIT
