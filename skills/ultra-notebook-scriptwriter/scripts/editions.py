#!/usr/bin/env python3
"""
Prompt Frameworks & Standard Documentary Specification (`editions.py`)

Preserves the exact word-for-word prompts from the Standard Research-Based Documentary
generator (`generate-yt-script-v2.ps1` — Dhruv Rathee x Mohak Mangal x Open Letter style)
with:
  - Stage 0A: 3-Option Documentary `TOPIC` Chooser from raw titles, context notes, or YouTube URLs
  - Stage 0B: Dynamic `N` (`NUM_RESEARCH_QUERIES`) Deep Research Query + Chapter Ideation
  - Optional `YOUR_TOUCH` Creator Editorial Direction (or pure default theme when skipped)
  - Romanized Hinglish translation (`full-script-hinglish.md`)
"""

from __future__ import annotations

from typing import Any


def clean_your_touch(your_touch: str | list[str] | None) -> str:
    """Normalizes `your_touch`; returns empty string when skipped/default."""
    if your_touch is None:
        return ""
    if isinstance(your_touch, list):
        lines = [str(x).strip() for x in your_touch if str(x).strip() and not str(x).strip().startswith("#")]
        text = "\n".join(lines).strip()
    else:
        lines = [
            ln.strip()
            for ln in str(your_touch).splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        text = "\n".join(lines).strip()

    if text.lower() in {"", "skip", "skipped", "none", "no", "default", "n/a", "na"}:
        return ""
    return text


# ===========================================================================
# STAGE 0A: 3-OPTION `TOPIC` PROPOSER (Title / Context / YouTube Link -> 3 Options)
# ===========================================================================

def build_propose_topics_prompt(raw_hint: str = "", extra_context: str = "") -> str:
    hint_block = ""
    if raw_hint.strip():
        hint_block += f"\nUSER'S INITIAL IDEA / TITLE: {raw_hint.strip()}"
    if extra_context.strip():
        hint_block += f"\nUSER'S EXTRA CONTEXT / NOTES: {extra_context.strip()}"

    return f"""You are an expert investigative YouTube documentary showrunner (in the style of Dhruv Rathee, Mohak Mangal, and Open Letter).
Analyze ALL uploaded sources, transcripts, and context in this notebook carefully.{hint_block}

Generate EXACTLY 3 distinct, compelling, high-curiosity 1-line documentary TOPIC options that the creator can choose from:
- Option 1: Direct Investigative / Fact-Check & Evidence Breakdown angle (sharp, factual, myth-vs-reality framing).
- Option 2: Systemic / Hidden Agenda, Selective Outrage, or Power-Dynamics angle (exposing deeper incentives, contradictions, or institutional mechanics).
- Option 3: Cultural, Psychological & Empirical Impact angle (connecting hard data, human behavior, and real-world stakes).

Each option should be a clear, specific 1-line documentary topic/title (10 to 22 words).

Return ONLY a valid JSON object matching this exact schema, with no markdown fences or extra commentary:
{{
  "summary": "1-2 sentence overview of the core subject detected from the input/sources",
  "options": [
    "Option 1 documentary topic",
    "Option 2 documentary topic",
    "Option 3 documentary topic"
  ]
}}"""


# ===========================================================================
# STAGE 0B: DYNAMIC `N` DEEP RESEARCH QUERIES + CHAPTER TITLES (`yt-script-input.txt`)
# ===========================================================================

def build_topic_ideation_prompt(
    topic: str,
    num_queries: int = 5,
    your_touch: str | None = None,
) -> str:
    n_q = max(1, int(num_queries or 5))
    touch_clean = clean_your_touch(your_touch)

    if touch_clean:
        touch_block = f"""
CREATOR'S "YOUR TOUCH" (SPECIFIC ARGUMENTS, COUNTER-EXAMPLES & SCRIPT INSTRUCTIONS):
{touch_clean}

CRITICAL REQUIREMENT FOR "YOUR TOUCH":
- Your {n_q} Deep Research queries MUST be specifically engineered so NotebookLM Deep Research finds primary empirical studies, official crime/economic statistics, historical incident/court records, age-rating/regulatory facts, and documented media examples that test, verify, and substantiate EVERY point in "YOUR TOUCH" alongside the core topic.
- Automatically correct any informal spelling/typos in names, films, games, or terms when writing the search queries.
- Your 4 to 6 section titles MUST structure the documentary's narrative arc so the creator's "YOUR TOUCH" arguments build logically from Setup -> Evidence & Tension -> Systemic Reveal -> Resolution."""
    else:
        touch_block = """
THEME MODE: Default Investigative Documentary Theme.
Cover the full investigative arc across the queries: (1) immediate shocking hook / inciting incident, (2) historical context & origins, (3) systemic mechanics & empirical studies, (4) human impact, controversies & counter-arguments, and (5) broader real-world & future implications."""

    example_queries = ", ".join([f'"Deep research query {i}"' for i in range(1, n_q + 1)])

    return f"""You are an expert investigative YouTube documentary researcher and scriptwriter.
I am making a YouTube documentary on the chosen TOPIC:
"{topic}"
{touch_block}

Using the sources and context in this notebook, generate:
1. "queries": EXACTLY {n_q} highly specific, deep-dive research queries to feed into Google NotebookLM Deep Research (`--mode deep`) to uncover academic studies, empirical statistics, investigative journalism, primary documents, and verified counter-evidence. Each query must target a distinct angle without overlap.
2. "titles": EXACTLY 5 compelling section titles (subtopics) forming a tight narrative arc (Setup, Tension, Reveal, Climax/Resolution), written like high-retention YouTube documentary chapters (use hyphens `-`, not em-dashes).

Return ONLY a valid JSON object matching this exact schema, with no markdown fences or extra text:
{{
  "queries": [{example_queries}],
  "titles": ["Section 1", "Section 2", "Section 3", "Section 4", "Section 5"]
}}"""


# ===========================================================================
# EDITION RESOLVER (Always `standard` Research Documentary v2)
# ===========================================================================

def normalize_style_name(style: str | None = None) -> str:
    return "standard"


def get_edition_spec(
    style: str | None,
    topic: str,
    target_minutes: int,
    audience_context: str = "young Indian audience (18 to 35, urban, educated, Hindi-English bilingual)",
    your_touch: str | None = None,
) -> dict[str, Any]:
    return _standard_v2_spec(topic, target_minutes, audience_context, your_touch=your_touch)


# ===========================================================================
# STANDARD GENERATOR: `generate-yt-script-v2.ps1` (Verbatim + Optional `YOUR_TOUCH`)
# ===========================================================================

def _standard_v2_spec(
    topic: str,
    target_minutes: int,
    audience_context: str,
    your_touch: str | None = None,
) -> dict[str, Any]:
    wpm = 150
    total_words = target_minutes * wpm
    end_minutes = max(target_minutes - 2, 4)
    touch_clean = clean_your_touch(your_touch)

    persona_touch_suffix = (
        " Integrate the creator's 'Your Touch' editorial thesis, comparisons, and structural instructions "
        "while backing every factual claim, date, study, and statistic strictly with verified sources."
        if touch_clean
        else ""
    )

    analysis_touch_note = (
        f"\nCREATOR'S 'YOUR TOUCH' EDITORIAL POINTS TO EXAMINE & SUBSTANTIATE WITH VERIFIED SOURCE CITATIONS:\n"
        f"{touch_clean}\n"
        f"(Explicitly test, fact-check, and extract hard empirical citations, dates, and data from the notebook sources relevant to these points.)"
        if touch_clean
        else ""
    )

    outline_touch_note = (
        f"\n\nCREATOR'S 'YOUR TOUCH' MANDATE (MUST BE MAPPED ACROSS THE OUTLINE):\n"
        f"{touch_clean}\n"
        f"- Assign every point, comparison, counter-example, and instruction above to its strongest section (`HOOK`, `INTRO`, `SECTION 1..N`, or `OUTRO`) and pair each with verified facts/citations from the notebook sources."
        if touch_clean
        else ""
    )

    section_touch_note = (
        f"\n\nCREATOR'S 'YOUR TOUCH' DIRECTION:\n"
        f"{touch_clean}\n"
        f"- Weave the creator's arguments, comparisons, and instructions that belong in this section organically into the spoken voiceover, sharpened with exact dates, empirical studies, and statistics from the sources. Never paste raw bullet points mechanically, and never invent unverified facts."
        if touch_clean
        else ""
    )

    return {
        "style": "standard",
        "label": "Full Research-Based Documentary (v2 - Dhruv Rathee / Mohak Mangal / Open Letter)",
        "your_touch": touch_clean,
        "script_header": (
            f"# {topic}\n"
            f"## YouTube Script | Full Research-Based Documentary\n"
            f"## Generated with Advanced Prompting | v2 (`/ultra-notebook`)\n\n---\n"
        ),
        "hinglish_header": (
            f"# {topic}\n"
            f"## YouTube Script | Hinglish (Hindi-English Mix)\n"
            f"## Auto-translated from English script | v2 (`/ultra-notebook`)\n\n---\n"
        ),
        "wpm": wpm,
        "reserved_minutes": 5,
        "has_intro_section": True,
        "intro_header": "INTRO",
        "section_keyword": "SECTION",
        "outro_header": "OUTRO",
        "default_artifacts": ["study_guide", "briefing_doc", "mind_map"],
        "notebook_persona": (
            "You are an investigative documentary scriptwriter and researcher for YouTube, specializing in the style "
            "of Indian creators like Dhruv Rathee, Mohak Mangal, and Open Letter. Your approach: Always prioritize "
            "verified facts and source citations. Build narrative tension through progressive revelation. Use concrete "
            "examples before abstract conclusions. Write in a conversational but information-dense Hindi-English style. "
            "Frame every topic through its human impact and systemic implications. Maintain journalistic rigor while "
            "making complex topics accessible." + persona_touch_suffix
        ),
        "analysis_phases": [
            (
                "A",
                "Essential Questions",
                (
                    f"PERSONA: You are a senior documentary researcher preparing a comprehensive brief for a lead scriptwriter.\n"
                    f"TASK: Analyze ALL uploaded sources about '{topic}' and generate exactly 5 essential questions that, when answered, capture the main points and core meaning of the entire corpus.\n"
                    f"CONSTRAINTS: When formulating your questions -- (a) Address the central theme or argument. (b) Identify key supporting ideas and evidence. (c) Highlight the most important facts, statistics, or evidence. (d) Reveal the author's or subject's purpose, perspective, or hidden motivations. (e) Explore significant implications, consequences, or conclusions that a viewer should walk away understanding.{analysis_touch_note}\n"
                    f"FORMAT: List each question numbered 1 through 5, then answer each question in detail with direct citations from the sources. Use markdown headers for each question-answer pair."
                ),
            ),
            (
                "B",
                "Surprising Insights",
                (
                    f"PERSONA: You are a curiosity-driven investigative journalist known for finding non-obvious angles.\n"
                    f"TASK: From all uploaded sources about '{topic}', identify the 7 to 10 most surprising, unexpected, counterintuitive, or especially interesting facts, ideas, or insights.\n"
                    f"CONSTRAINTS: For each insight -- (a) Explain in one sentence WHY it is surprising or noteworthy. (b) Include a direct quote from the sources that supports it. (c) Rate its 'hook potential' for a YouTube audience on a scale of 1 to 5. (d) Focus specifically on facts that challenge common assumptions, reveal hidden truths, or create cognitive dissonance. Avoid generic or widely-known information.{analysis_touch_note}\n"
                    f"FORMAT: Number each insight 1 through 10. Use bold for the insight title, then bullet points for why-surprising, quote, and hook-potential."
                ),
            ),
            (
                "C",
                "Dialectical Lens",
                (
                    f"PERSONA: You are a philosophy professor moderating an academic debate.\n"
                    f"TASK: Construct a structured debate between two imaginary scholars who interpret the core arguments about '{topic}' in opposing ways.\n"
                    f"CONSTRAINTS: Scholar A must argue the strongest version of the primary thesis presented in the sources. Scholar B must argue the strongest counterargument, skeptical position, or alternative interpretation. Each scholar must cite at least 3 specific passages, statistics, or facts from the sources to support their position. After the debate, provide a moderator's synthesis identifying which interpretation is better supported by the evidence and what remains genuinely ambiguous.{analysis_touch_note}\n"
                    f"FORMAT: Use markdown headers for Scholar A's Position, Scholar B's Position, and Moderator's Synthesis. Use blockquotes for direct source citations."
                ),
            ),
            (
                "D",
                "Spider Web -- Interconnections",
                (
                    f"PERSONA: You are a systems-thinking analyst who specializes in finding hidden connections between ideas.\n"
                    f"TASK: Map out all interconnected ideas, themes, and implications around the core concept of '{topic}' as found in the sources.\n"
                    f"CONSTRAINTS: (a) Identify the central node or core idea. (b) Map 5 to 8 secondary ideas that directly connect to it. (c) For each secondary idea, identify what other topics, systems, or consequences it silently touches upon or depends on. (d) Highlight any unexpected connections between seemingly unrelated points in the sources. (e) Identify which connections would be most powerful for a documentary narrative.\n"
                    f"FORMAT: Use a hierarchical bullet list. Core idea at top, then secondary nodes indented, then tertiary connections further indented. Mark the 3 best narrative connections with a star emoji."
                ),
            ),
            (
                "E",
                "Cultural Mirror -- Indian Context",
                (
                    f"PERSONA: You are an Indian documentary researcher who contextualizes global stories for a {audience_context}.\n"
                    f"TASK: Take the key arguments and findings about '{topic}' from the sources and reframe them for an Indian context.\n"
                    f"CONSTRAINTS: (a) How does this topic directly affect or relate to India and Indians? (b) What Indian parallels, case studies, policies, or cultural references apply? (c) What would a viewer in Mumbai, Delhi, or Bangalore find personally relevant about this? (d) Are there Indian statistics, laws, or events that strengthen or complicate the argument? (e) What Indian cultural assumptions might a viewer bring that the script should address or challenge? If the topic is already India-specific, deepen the regional and cultural nuances instead.{analysis_touch_note}\n"
                    f"FORMAT: Use markdown headers for each dimension. Include specific Indian examples, names, and data where available."
                ),
            ),
            (
                "F",
                "Human Stories",
                (
                    f"PERSONA: You are a narrative producer who specializes in finding the human angle in data-heavy stories.\n"
                    f"TASK: From all sources about '{topic}', identify every personal story, case study, anecdote, individual example, or human-impact moment.\n"
                    f"CONSTRAINTS: For each story -- (a) Name the person or describe the situation concretely. (b) Explain what happened to them in 2 to 3 sentences. (c) Identify which part of the documentary narrative this story would best illustrate (hook, a specific section, outro). (d) Rate its emotional impact from 1 to 5. (e) Note whether this can be verified from the sources or needs additional fact-checking.\n"
                    f"FORMAT: Number each story. Use bold for the person or situation name. Include all five elements as sub-bullets."
                ),
            ),
            (
                "G",
                "Gap Analysis",
                (
                    f"PERSONA: You are a fact-checker and editorial quality reviewer for a documentary production.\n"
                    f"TASK: After analyzing all sources about '{topic}', identify what is missing, weak, or unverified.\n"
                    f"CONSTRAINTS: Identify -- (a) Questions the sources raise but do not answer. (b) Claims made without sufficient supporting evidence. (c) Perspectives, stakeholders, or demographics not represented. (d) Time periods, regions, or contexts not covered. (e) Data points cited without clear methodology or attribution. (f) Areas where the script should add a disclaimer or hedge its claims.{analysis_touch_note}\n"
                    f"FORMAT: Organize into a numbered list grouped by category. For each gap, suggest in one sentence what additional source or verification step would be needed."
                ),
            ),
        ],
        "audio_instruction": (
            f"Structure this as a storytelling narrative about '{topic}'. Begin with the setup and background context. "
            f"Then present the central challenge or problem identified in the sources. Walk through the journey and evolution "
            f"of the situation, building tension with evidence. Arrive at the resolution or current state of findings. "
            f"End with the lesson and what listeners should take away. Make data come alive through narrative techniques "
            f"and real examples from the sources."
        ),
        "outline_prompt": (
            f"PERSONA: You are a senior YouTube documentary scriptwriter who has written for channels like Dhruv Rathee, Mohak Mangal, and Open Letter. You combine investigative depth with structural clarity and emotional impact.\n\n"
            f"TASK: Using ALL sources and the analysis we have done so far about '{topic}', create a detailed script outline for a YouTube documentary video of approximately {target_minutes} minutes (about {total_words} words of narration).\n\n"
            f"CONSTRAINTS:\n"
            f"- Every section must cite specific evidence from the sources.\n"
            f"- The narrative must follow the principle of progressive revelation: start with what the audience thinks they know, then systematically dismantle and rebuild their understanding.\n"
            f"- Include moments of cognitive dissonance (where expectations are challenged).\n"
            f"- Balance information density with emotional breathing room.\n"
            f"- No section should be pure exposition, each must have a narrative purpose.{outline_touch_note}\n\n"
            f"FORMAT: Structure the outline as follows:\n"
            f"1. HOOK (0:00 to 1:30) -- The scroll-stopper. Specify the exact shocking fact, contradiction, or provocative question from the sources. Explain why this specific hook will create irresistible curiosity.\n"
            f"2. INTRO (1:30 to 3:00) -- The contract with the viewer. What is this story about? Who are the key players? What will the viewer understand by the end that they do not understand now? Why should they care personally?\n"
            f"3. SECTIONS (3:00 to {end_minutes}:00) -- 3 to 6 major content sections. For each section specify:\n"
            f"   a. Section title and estimated time range\n"
            f"   b. Core thesis or argument (one sentence)\n"
            f"   c. Key evidence: at least 2 specific stats, quotes, or events from sources\n"
            f"   d. Narrative technique: how this section builds tension or reveals information\n"
            f"   e. [VISUAL] suggestion for the dominant visual approach\n"
            f"   f. [TONE] marker for narrator delivery\n"
            f"   g. Transition: the question or tension that pulls the viewer into the next section\n"
            f"4. OUTRO (last 2 minutes) -- The elevation. Move from the specific case to a universal truth about society, power, or systems. End with a thought-provoking final line that reframes everything the viewer just watched. No generic call-to-action."
        ),
        "hook_prompt": (
            f"PERSONA: You are the lead scriptwriter for an investigative YouTube documentary. Your hooks have a 90%+ audience retention rate in the first 30 seconds because you master the art of cognitive dissonance and irresistible curiosity.\n\n"
            f"TASK: Write the HOOK section (0:00 to 1:30) for the YouTube documentary about: {topic}.\n\n"
            f"CONSTRAINTS:\n"
            f"- Open with the single most surprising or counterintuitive fact from the sources. Do NOT use a generic question. Use a specific, verified claim that makes the viewer think 'Wait, that can't be right.'\n"
            f"- Follow immediately with a second line that deepens the mystery or raises the stakes.\n"
            f"- Within 45 seconds, the viewer must understand: something they believed is wrong, or something they never knew is shocking.\n"
            f"- Use ONLY verified facts from the sources. No fabrication.\n"
            f"- The final line of the hook must frame the entire video's thesis in one compelling sentence.\n"
            f"- Write in voiceover narration style: first person, spoken to camera, conversational but information-dense.{section_touch_note}\n\n"
            f"FORMAT:\n"
            f"- Use ## HOOK as the markdown header.\n"
            f"- Include [VISUAL: ...] directions describing what the viewer sees on screen for each beat.\n"
            f"- Include [TONE: ...] marker (e.g., Urgent, Measured, Disbelief).\n"
            f"- Target approximately 200 to 225 words (90 seconds of narration at 150 wpm).\n"
            f"- Output ONLY the section markdown -- no preamble and no closing chat offer."
        ),
        "intro_prompt": (
            f"PERSONA: You are a documentary scriptwriter who excels at 'the contract' -- the section where you earn the viewer's trust and commitment to watch the full video.\n\n"
            f"TASK: Write the INTRO section (1:30 to 3:00) for the YouTube documentary about: {topic}.\n\n"
            f"CONSTRAINTS:\n"
            f"- Set the stage: What is this story really about underneath the surface? Who are the key players, institutions, or forces at work?\n"
            f"- Establish credibility: Reference the breadth and quality of sources used (academic papers, investigative reports, official documents, expert testimony). Do not name specific sources, but convey that this is deeply researched.\n"
            f"- Make the viewer's contract explicit: Tell them exactly what they will understand by the end of this video that they do not understand right now. Frame it as a transformation of understanding.\n"
            f"- Connect to the viewer personally: Why should someone in India, aged 18 to 35, care about this right now?\n"
            f"- Write in voiceover narration style: conversational, information-dense, Hindi-English tone where natural.{section_touch_note}\n\n"
            f"FORMAT:\n"
            f"- Use ## INTRO as the markdown header.\n"
            f"- Include [VISUAL: ...] directions for each beat.\n"
            f"- Include [TONE: ...] marker.\n"
            f"- Target approximately 200 to 225 words.\n"
            f"- Output ONLY the section markdown -- no preamble and no closing chat offer."
        ),
        "section_prompt_fn": lambda idx, total, title_clause, header_directive, section_words, section_minutes, outline_text: (
            f"PERSONA: You are an investigative documentary narrator who combines the analytical rigor of a journalist with the storytelling instinct of a filmmaker. You never just list facts -- you reveal them through a narrative arc.\n\n"
            f"TASK: Write SECTION {idx} of {total} for the YouTube documentary about: {topic}. {title_clause} Follow the outline generated in Step 8.\n\n"
            f"CONSTRAINTS:\n"
            f"- NARRATIVE ARC: Structure this section as Setup to Tension to Reveal to Transition.\n"
            f"  - Setup (first 20%): Establish what the audience thinks they know or what the situation appeared to be.\n"
            f"  - Tension (middle 60%): Introduce the complication, the hidden truth, the data that challenges assumptions. Layer evidence progressively -- each fact should deepen the previous one.\n"
            f"  - Reveal (next 15%): The key insight or conclusion of this section. This should feel earned, not stated.\n"
            f"  - Transition (final 5%): A question, tension, or cliffhanger that pulls the viewer into the next section.\n"
            f"- Include specific facts, dates, names, statistics, and direct quotes from sources. Do not use vague attribution like 'studies show' -- name the study, date, or institution.\n"
            f"- Use concrete-to-abstract storytelling: Start with a specific person, event, or example, then zoom out to the systemic pattern.\n"
            f"- Include subsections with ### headers if the section covers multiple angles.\n"
            f"- Write in voiceover narration style: first person, spoken to camera, conversational but dense.{section_touch_note}\n\n"
            f"FORMAT:\n"
            f"- {header_directive}\n"
            f"- Include [VISUAL: ...] directions for each subsection.\n"
            f"- Include [TONE: ...] markers (e.g., Investigative, Revelatory, Empathetic, Urgent).\n"
            f"- Target approximately {section_words} words ({section_minutes} minutes of narration at 150 wpm).\n"
            f"- Output ONLY the section markdown -- no preamble and no closing chat offer."
        ),
        "outro_prompt": (
            f"PERSONA: You are a philosophical essayist writing the final two minutes of a documentary that will determine whether the viewer shares the video or closes the tab. Your outros are known for making people sit in silence for a moment after the video ends.\n\n"
            f"TASK: Write the OUTRO / CONCLUSION (last 2 minutes) for the YouTube documentary about: {topic}.\n\n"
            f"CONSTRAINTS:\n"
            f"- Return to the hook's opening image, fact, or question -- but now the viewer understands it completely differently. Create a deliberate echo that shows how far their understanding has traveled.\n"
            f"- Elevate from the specific case to a universal truth about society, power, systems, or human nature. The viewer should feel that this story is actually about something bigger than '{topic}'.\n"
            f"- Include a 'why this matters NOW' moment: connect the topic directly to the viewer's present reality, their generation, their country, their daily life.\n"
            f"- End with a thought-provoking final line -- not a question, not a call to action, but a statement that reframes everything. The kind of line that gets quoted in comments.\n"
            f"- Write in voiceover narration style: reflective, measured, building to the final line.{section_touch_note}\n\n"
            f"FORMAT:\n"
            f"- Use ## OUTRO as the markdown header.\n"
            f"- Include [VISUAL: ...] directions.\n"
            f"- Include [TONE: Philosophical, reflective, building to quiet power] marker.\n"
            f"- Target approximately 300 words (2 minutes of narration at 150 wpm).\n"
            f"- Output ONLY the section markdown -- no preamble and no closing chat offer."
        ),
        "production_prompt": (
            f"PERSONA: You are a video production manager preparing the handoff package from script to post-production.\n\n"
            f"TASK: Based on the full documentary script we just wrote about '{topic}', create comprehensive production appendices.\n\n"
            f"FORMAT: Include the following sections with markdown headers:\n"
            f"1. ## VISUALS TO SOURCE -- A checklist of every piece of visual media needed: archival footage, photographs, documents, maps, data graphics, animations. For each item, note which script section needs it and suggest where to find it (stock footage sites, government archives, news outlets).\n"
            f"2. ## TONE MARKERS -- A timestamp-based tone guide for the narrator, covering the entire script from 0:00 to the end.\n"
            f"3. ## KEY PHRASES TO EMPHASIZE -- 8 to 12 powerful one-line statements from the script to display as kinetic text overlays on screen. Choose lines with maximum visual and emotional impact.\n"
            f"4. ## CREDIBILITY STRATEGY -- A brief analysis of how this script builds viewer trust through its sourcing, evidence quality, and acknowledgment of limitations.\n"
            f"5. ## VIDEO BREAKDOWN -- A markdown table with columns: Section, Topic, Duration, Visual Style, Emotional Beat.\n"
            f"6. ## PRODUCTION NOTES -- Technical notes including: visual approach (color grading, graphic style), narrative pacing guidance, sound design suggestions (music mood by section, SFX moments), and B-roll priority list."
        ),
        "metadata_prompt": (
            f"PERSONA: You are a YouTube strategist who optimizes for both algorithmic discoverability and genuine audience engagement. You specialize in Indian educational and documentary content.\n\n"
            f"TASK: Generate YouTube publishing metadata for the documentary video about: {topic}.\n\n"
            f"CONSTRAINTS:\n"
            f"- Titles must be curiosity-driven and slightly provocative, but must not misrepresent the content. Hindi-English mix is acceptable and encouraged for Indian audience.\n"
            f"- Description must be SEO-optimized with natural keyword density. Timestamps must match the script structure exactly.\n"
            f"- Tags should cover the topic, related subtopics, comparable creators, and trending search terms in this niche.\n"
            f"- Hashtags should balance discoverability with specificity.\n"
            f"- Include the word 'script' nowhere in the output -- this metadata is for the published video.\n\n"
            f"FORMAT:\n"
            f"1. ## TITLE OPTIONS -- Five compelling title options in Dhruv Rathee and Abhi and Niyu style.\n"
            f"2. ## VIDEO DESCRIPTION -- 500+ words, SEO-optimized, with chapter timestamps matching the script sections, resources mentioned, and social media links placeholder.\n"
            f"3. ## TAGS -- 12 to 15 relevant search tags as a comma-separated list.\n"
            f"4. ## HASHTAGS -- 6 to 8 hashtags.\n"
            f"5. ## THUMBNAIL CONCEPTS -- 3 thumbnail ideas describing the visual composition, text overlay, and emotional appeal."
        ),
        "hinglish_persona": (
            "PERSONA: You are a bilingual Indian content creator who speaks the natural Hindi-English mix (Hinglish) used by educated urban Indians aged 18-35 in cities like Delhi, Mumbai, and Bangalore. You are NOT a formal translator - you speak the way real Indians talk in everyday life. "
            "RULES: "
            "- Use NATURAL code-switching like real Indians do. "
            "- KEEP in English: technical terms, proper nouns, names, statistics, dates, numbers, study names, report titles, and common English phrases Indians use (like mental health, red flag, toxic, boundaries, literally, basically, actually). "
            "- CONVERT to Hindi: connector words (toh, aur, lekin, kyunki), verbs (hai, tha, hoga, karte hain), pronouns (aap, hum, unka), common expressions (suno, samjho, dhyan do). "
            "- DO NOT use Devanagari script. Everything in Roman/Latin alphabet only. "
            "- PRESERVE all markdown formatting: ## headers, ### subheaders, [VISUAL: ...] directions, [TONE: ...] markers, bullet points, bold text. "
            "- Maintain the same emotional intensity and pacing as the original. "
            "FORMAT: Output ONLY the rewritten section in Hinglish. No notes or preamble."
        ),
        "section_header_regex": r"^##\s+(HOOK|INTRO|SECTION\s+\d+.*|OUTRO)\s*$",
    }


PRODUCTION_CUES_PROMPT_TEMPLATE = """PERSONA: You are a senior post-production script director structuring narration into numbered visual/audio production beats.

TASK: Transform the narration script below about '{topic}' into a complete production-ready beat script containing EXACTLY two top-level sections in order:
1. `## STRUCTURE`
2. `## EDITED SCRIPT WITH PRODUCTION ELEMENTS`

RULES:
- Preserve the narration voice and language (including Hinglish if written in Hinglish) -- fix only obvious typos/punctuation, do not add new claims or CTAs.
- Organize into logical production sections (`SECTION 1 - ...`, `SECTION 2 - ...`), each with a one-sentence `Purpose:` line in `## STRUCTURE`.
- In `## EDITED SCRIPT WITH PRODUCTION ELEMENTS`, break narration into continuously numbered beats (`1.`, `2.`, `3.`, ... never restarting per section), 1 to 4 sentences per beat.
- Append inline production cues directly on the same line using ONLY these tags, each immediately followed by `[start: <short phrase> end: <short phrase>]` anchored to words in that beat:
  `[AI Video: <cinematic prompt, 16:9>][start: ... end: ...]`
  `[AI Image: <symbolic/metaphor prompt, 16:9>][start: ... end: ...]`
  `[Motion Graphics: <clean minimal graphic>][start: ... end: ...]`
  `[Animated Text: "<short 2-4s key line>"][start: ... end: ...]`
  `[BGM: <music mood transition>][start: ... end: ...]`
  `[SFX: <subtle diegetic/emotional sound>][start: ... end: ...]`
- Every beat MUST include at least one visual cue (`[AI Video]`, `[AI Image]`, or `[Motion Graphics]`), and every AI Video/Image prompt MUST include `16:9`.

SCRIPT TO STRUCTURE:
{script_body}
"""
