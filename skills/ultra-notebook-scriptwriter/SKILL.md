---
name: ultra-notebook-scriptwriter
description: >-
  End-to-end, Deep-Research-first YouTube documentary scriptwriting workflow powered by Google NotebookLM (`/ultra-notebook` or standalone `notebook-assistant`) at $0 API cost. Accepts a raw title, rough context, or YouTube video link; proposes 3 documentary TOPIC options (or lets the user describe their own); asks for the number of RESEARCH_QUERIES and optional "Your Touch" arguments/instructions; generates `yt-script-input.txt` (`TOPIC`, `YOUR_TOUCH`, `RESEARCH_QUERIES`, `SECTION_TITLES`) for user approval before running NotebookLM Deep Research (`--mode deep`); and produces the full `standard` Research-Based Documentary (v2 — Dhruv Rathee / Mohak Mangal / Open Letter style) 7-phase analysis, Studio Study Guide/Briefing Doc/Mind Map, outline, English script + 6-part production notes, YouTube SEO metadata, and Romanized Hinglish translation. Use whenever the user asks to research or write a YouTube documentary script.
---

# Ultra Notebook Scriptwriter (`standard` Deep-Research Documentary Workflow)

Produces deeply researched, source-cited **Standard Research-Based YouTube Documentaries** (`v2` — Dhruv Rathee × Mohak Mangal × Open Letter style) end-to-end inside Google NotebookLM at **\$0 API token cost** (`paid_api_fallback: DISABLED`).

## Mandatory Safety & Style Invariants

- **Zero Paid API Cost**: Never call paid Gemini/OpenAI/Vertex APIs (`disable_paid_api_fallback: true`). Topic ideation, query formulation, Deep Research, 7-phase analysis, Studio artifacts, English scriptwriting, and Hinglish translation all execute inside Google NotebookLM.
- **Always `standard` Style & No Studio Visual Prompts**: Always use `--style standard` (*Full Research-Based Documentary v2*: `HOOK` -> `INTRO` -> `SECTION 1..N` -> `OUTRO` at 150 wpm with `[VISUAL]` + `[TONE]` markers and Romanized Hinglish translation). Never generate `visual-prompts.md`.
- **No Destructive Notebook Deletion**: Never delete an existing NotebookLM notebook without explicit user confirmation.
- **Interactive Browser Auth Only**: Never ask the user to paste cookies, passwords, or OAuth tokens into chat. If unauthenticated, run `python "<SKILL_DIR>/scripts/setup_env.py" --login`.

---

## Onboarding / Installation Flow (When User Asks to Install This Skill)

When a user gives the GitHub link (`https://github.com/singhaniket-hue/ultra-notebook-scriptwriter`) to Antigravity, Claude, ChatGPT / Codex, or Cursor and asks to install or use this skill:

### Mode A: Local Terminal Agents (Antigravity, Claude Code, OpenAI Codex, Cursor)

1. **Install Backend, Copy Skill to Local Agent Directories & Check Auth**:
   ```bash
   python "<SKILL_DIR>/scripts/setup_env.py" --install --install-skill all --check
   ```
   - Automatically detects `/ultra-notebook` (Ultra Control Center) if present, or installs standalone `notebook-assistant` into `~/.notebook-assistant-cli`.
   - Installs `ultra-notebook-scriptwriter` across Antigravity (`~/.gemini/config/skills/`), Claude (`~/.claude/skills/`), ChatGPT / Codex (`~/.codex/skills/` & `~/.agents/skills/`), and Cursor (`~/.cursor/skills/`).
2. **One-Time Google NotebookLM Browser Sign-In (Only If `authenticated: false`)**:
   ```bash
   python "<SKILL_DIR>/scripts/setup_env.py" --login
   ```
   - Launches Chrome/Edge so the user signs in to Google NotebookLM directly. Confirm readiness with `setup_env.py --check`, then ask the user for a **title, rough context, or YouTube video link** to begin writing a documentary script.

### Mode B: Web / Cloud Chat Assistants Without Local Shell Access (ChatGPT Web `chatgpt.com`, `claude.ai` Web)

If you are running in a browser chat environment without access to the user's local machine terminal:
1. Read this `SKILL.md` and `https://raw.githubusercontent.com/singhaniket-hue/ultra-notebook-scriptwriter/main/skills/ultra-notebook-scriptwriter/scripts/editions.py` so you have the full workflow and verbatim `standard` (`v2`) prompts loaded in context.
2. Confirm to the user that **Ultra Notebook Scriptwriter is active**, and ask them to share **a title, rough context, or YouTube video link**.
3. Run the exact same **Steps 1 -> 3** interactively in chat:
   - Propose **3 documentary `TOPIC` options** (using web browsing if a YouTube link or current topic is given) or let them describe their own.
   - Ask for the **number of `RESEARCH_QUERIES`** and **`Your Touch`** *(optional — skip keeps default theme)*.
   - Generate the exact `yt-script-input.txt` file (`[STYLE] standard`, `[TOPIC]`, `[YOUR_TOUCH]`, `[NUM_RESEARCH_QUERIES]`, `[RESEARCH_QUERIES]`, `[SECTION_TITLES]`, `[GENERATE_ARTIFACTS] yes`, `[GENERATE_HINGLISH] yes`) and ask if you can proceed or if changes are needed.
4. Once approved in Step 3, give the user:
   - Their downloadable/copyable `yt-script-input.txt` plus the exact 1-command local runner (`python skills/ultra-notebook-scriptwriter/scripts/run_script_pipeline.py --input-file yt-script-input.txt`) to run automated Deep Research + script generation inside their Google NotebookLM account, **or** step-by-step verbatim prompts from `editions.py` if they are pasting into `notebooklm.google.com` manually.

---

## Mandatory Script-Writing Prompt Flow (Follow in Exact Order!)

Whenever the user wants to write a script and provides **a raw title**, **some rough context/notes**, or **YouTube video / article URL(s)**, you **MUST** follow Steps 1 -> 4 in order. **Never launch Step 4 Deep Research until the user approves `yt-script-input.txt` in Step 3.**

### Step 1: Propose 3 `TOPIC` Options & Ask User Intake Questions

1. Verify environment readiness (`python "<SKILL_DIR>/scripts/setup_env.py" --check`).
2. Run Phase A (`--propose-topics --json`) on whatever raw input the user gave (title, context, and/or YouTube URLs):
   ```bash
   python "<SKILL_DIR>/scripts/run_script_pipeline.py" --propose-topics --json \
     [--topic "User's raw title or idea"] \
     [--context "User's rough context or notes"] \
     [--from-urls "https://www.youtube.com/watch?v=..."]
   ```
   Save the returned `notebook_id` and the 3 `topic_options`.
3. Ask the user these **3 intake questions** clearly (using your structured question tool if available, or concise numbered questions):
   1. **Choose `TOPIC`**: Present the **3 generated `TOPIC` options** and ask the user to **pick 1, 2, or 3 — or describe their own custom `TOPIC`**.
   2. **Number of `RESEARCH_QUERIES`**: Ask **how many Deep Research queries (`RESEARCH_QUERIES`)** they want NotebookLM to run (e.g., `3`, `5` [recommended default], `7`, etc.).
   3. **Your Touch *(Optional — skip to keep default theme)***: Ask:
      > *"Your Touch (optional): Do you have specific points, arguments, counter-examples, incidents, or instructions you want woven into the script? (Reply with your bullet points/instructions, or say **skip** to keep the default investigative theme.)"*

### Step 2: Generate `yt-script-input.txt` Draft (`--generate-input-only`)

Once the user answers Step 1, generate the reproducible `yt-script-input.txt` configuration file **without** starting Deep Research yet:

```bash
python "<SKILL_DIR>/scripts/run_script_pipeline.py" --generate-input-only \
  --notebook-id "<notebook_id_from_step_1>" \
  --topic "<Chosen or Custom TOPIC>" \
  --num-queries <USER_NUM_QUERIES> \
  [--your-touch "<User's exact Your Touch points, or omit if skipped>"] \
  [--from-urls <any seed URLs>] \
  [--target-minutes 30] \
  --output-dir "./yt-output"
```

- If the user provided **Your Touch**, Stage 0B automatically engineers all `N` `RESEARCH_QUERIES` and `SECTION_TITLES` to empirically verify and gather hard studies, crime/economic statistics, historical records, and citations for every point in **Your Touch** alongside the main `TOPIC`.
- If the user skipped **Your Touch**, `[YOUR_TOUCH]` is marked `# (Default theme - skipped)` and uses the default balanced investigative documentary theme.

### Step 3: Show `yt-script-input.txt` & Ask Approval Before Deep Research

Show the user the generated `yt-script-input.txt` plan (`[TOPIC]`, `[YOUR_TOUCH]`, all `[RESEARCH_QUERIES]`, and `[SECTION_TITLES]`) with a link to the file, and ask:

> **"Here is your `yt-script-input.txt` plan. Can I proceed with NotebookLM Deep Research and script generation, or would you like any changes to the Topic, Your Touch points, Research Queries, or Section Titles?"**

- If the user requests changes, edit `<project_dir>/yt-script-input.txt` directly and confirm before proceeding.

### Step 4: Execute Deep Research & Write Full Documentary Inside NotebookLM

Once the user confirms **"proceed"**, run the full pipeline from the approved `yt-script-input.txt`:

```bash
python "<SKILL_DIR>/scripts/run_script_pipeline.py" \
  --input-file "<project_dir>/yt-script-input.txt"
```

- Runs **NotebookLM Deep Research (`--mode deep`)** for every query in `[RESEARCH_QUERIES]`, saving synthesized 30+ KB Deep Research reports (`research/deep-research-round-XX.md`) and importing discovered web sources in resilient chunks of 10.
- Seeds `[YOUR_TOUCH]` (if provided) as an editorial brief note and weaves every argument naturally into the 7-phase analysis (`research/analysis.md`), Studio artifacts (`study-guide.md`, `briefing-doc.md`, `mindmap.json`), `script-outline.md`, `full-script.md` (with 6-part Production Appendices), `youtube-metadata.md`, and Romanized `full-script-hinglish.md`.
- If interrupted at any stage, resume cleanly with:
  ```bash
  python "<SKILL_DIR>/scripts/run_script_pipeline.py" --resume-dir "<project_dir>"
  ```

---

## Output Package (`<output-dir>/<Topic_Slug>_<YYYY-MM-DD_HHmmss>/`)

- `yt-script-input.txt`, `research/queries.txt`, `research/subtopics.txt` — Approved research plan, `Your Touch` brief & chapter config
- `research/deep-research-round-XX.md` & `research/research-round-XX.json` — Synthesized NotebookLM Deep Research Markdown reports & source audits
- `research/analysis.md` — 7-phase grounded pre-script research brief (Phases A–G)
- `research/study-guide.md`, `research/briefing-doc.md`, `research/mindmap.json` — NotebookLM Studio reports & concept tree
- `script-outline.md` — Time- and word-budgeted narrative outline (`TargetMinutes * 150 wpm`)
- `full-script.md` — Complete section-by-section English documentary script + 6-part Production Appendices
- `youtube-metadata.md` — 5 title options, 500+ word SEO description with chapter timestamps, tags, hashtags, and 3 thumbnail concepts
- `full-script-hinglish.md` — Section-by-section Romanized Hinglish rewrite (`0` Devanagari characters) grounded by re-uploading `full-script.md` into the notebook
