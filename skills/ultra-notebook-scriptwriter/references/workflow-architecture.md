# Deep-Research-First Standard Documentary Architecture

This reference documents the complete **3-Option Topic Chooser -> Query Count + `Your Touch` -> `yt-script-input.txt` Approval -> NotebookLM Deep Research -> Verbatim Standard Research Documentary (`v2`) -> Romanized Hinglish** workflow running 100% inside Google NotebookLM at **\$0 API token cost**.

---

## End-to-End Stage Map

| Stage | Component | What Happens Inside NotebookLM (`/ultra-notebook`) | Output File(s) |
| :--- | :--- | :--- | :--- |
| **Pre-Flight** | Route & Quota | Verifies `paid_api_fallback=DISABLED`, cookie health, and daily/monthly NotebookLM quota (including `deep_research`) | Console / JSON |
| **Phase A** | 3-Option `TOPIC` Chooser (`--propose-topics`) | Ingests YouTube URL(s), context notes, or runs a fast orientation sweep on a raw title, then proposes **3 distinct documentary `TOPIC` options** so the user can choose 1–3 or describe their own | JSON / Console + `notebook_id` |
| **Phase B** | Plan Builder & Approval Gate (`--generate-input-only`) | Takes chosen `TOPIC`, user's requested `NUM_RESEARCH_QUERIES`, and optional `YOUR_TOUCH` points/instructions (or default theme if skipped); formulates exact `N` Deep Research queries and 5 chapter titles; writes `yt-script-input.txt` and pauses for user approval/edits | `yt-script-input.txt`, `research/queries.txt`, `research/subtopics.txt` |
| **Step 4** | AI Deep Research (`--mode deep`) | Dispatches all approved `[RESEARCH_QUERIES]` via `StartDeepResearch`, polls `PollResearch` until completed, extracts the full 30+ KB synthesized Deep Research Markdown report (`s[6][0]`) + web sources, and imports them in resilient chunks of 10 | `research/deep-research-round-XX.md`, `research/research-round-XX.json` |
| **Step 4.5** | Editorial Brief & Persona | Seeds `[YOUR_TOUCH]` (when provided) as a grounded editorial direction note and configures the `standard` investigative scriptwriter persona (`responseLength="longer"`) | Notebook source + Chat configuration |
| **Step 5** | 7-Phase Analysis | Runs verbatim Phases A–G (Essential Questions, Surprising Insights, Dialectical Debate, Spider Web Systems, Cultural Mirror Indian Context, Human Stories, Gap Analysis) while substantiating every `[YOUR_TOUCH]` point with source citations | `research/analysis.md` |
| **Step 6** | Studio Artifacts | Generates & downloads Study Guide, Briefing Doc, and Mind Map | `research/study-guide.md`, `briefing-doc.md`, `mindmap.json` |
| **Step 7** | Audio Draft | *(Optional)* Generates Deep-Dive storytelling Audio Overview | `research/narrative-audio.mp3` |
| **Step 8** | Script Outline | Generates full time- & word-budgeted outline (`TargetMinutes * 150 wpm`), mapping `[YOUR_TOUCH]` points across sections | `script-outline.md` |
| **Step 9** | Section Writing | Writes `## HOOK`, `## INTRO`, `## SECTION 1..N` (Setup -> Tension -> Reveal -> Transition), and `## OUTRO` in chained grounded turns with `[VISUAL]` and `[TONE]` markers | `full-script.md` |
| **Step 10** | Production & SEO | Appends verbatim 6-part Production Notes to `full-script.md` and saves YouTube packaging | `youtube-metadata.md` |
| **Step 11** | Hinglish Translation | Uploads `full-script.md` back into the notebook as a source, switches to Romanized Hinglish persona (zero Devanagari), translates every section, and resets persona | `full-script-hinglish.md` |
