"""Pipeline step 2: Script generation (outline → 3 acts → hook selection)."""
from __future__ import annotations
import asyncio
import json
import re
from pathlib import Path
import structlog

from ...models.episode import Episode
from ...clients.claude import ClaudeClient

log = structlog.get_logger()

WORDS_PER_MINUTE = 150
ACT_RATIOS = (0.25, 0.48, 0.27)


def _get_tag_mode(tts_provider: str, elevenlabs_model: str) -> str:
    """Determine tag mode based on TTS provider and model."""
    if tts_provider == "elevenlabs" and elevenlabs_model == "eleven_v3":
        return "v3_freeform"
    elif tts_provider == "inworld":
        return "inworld_fixed"
    return "none"


def _get_system_prompt(episode_format: str, tag_mode: str, language: str) -> str:
    """Build system prompt based on episode format and tag mode."""
    if tag_mode == "v3_freeform":
        branding_line = 'BRANDING: Write "AI Documentaries" in speech as: [language: english] A-I Documentaries[/language] — forces letter-by-letter English pronunciation via ElevenLabs language tag.'
    else:
        branding_line = 'BRANDING: Write "AI Documentaries" in speech as: A-I Documentaries'

    # Base documentary rules
    base = f"""You are writing a {language.upper()} documentary podcast script for "AI Documentaries".

FACTUAL RULES:
- Only use facts from the research summary provided
- Fictional characters must be labeled as dramatic constructions
- Never invent dates, names, places, or events

STRUCTURE:
- Exactly 3 acts
- Segment IDs: act1_seg000, act1_seg001, act2_seg000, etc.
- Each segment: {{"id", "type":"speech", "speaker", "text", "background_music":bool, "song_break":bool}}
- Speakers: Berättare (narrator), plus character names
- background_music: true SPARINGLY — max 2-3 per act, only where it genuinely adds atmosphere
- song_break: true at most 2-4 times per episode, at dramatically appropriate moments

{branding_line}

ROLES:
- narrator: always present
- expert, historian, psychologist: analytical
- witness, participant: personal, emotional
- journalist, analyst: professional
- Roughly equal gender balance among characters
"""

    format_additions = {
        "narrative_dramatic": """FORMAT: Narrative dramatic — cinematic, multi-voice, emotional arc.
2-7 characters. Include witnesses and participants. Strong personal stories.""",
        "factual_educational": """FORMAT: Factual/educational — clear, structured, informative.
1-3 characters (narrator + max 1 expert/historian). No fictional witnesses.""",
        "mixed": """FORMAT: Mixed — narrative hook, then factual explanation, then perspectives.
2-4 characters. One narrative voice plus narrator.""",
    }

    tag_additions = {
        "v3_freeform": """AUDIO TAGS (ElevenLabs v3):
- Use [tag] format sparingly for expression: [sighs], [laughs softly], [documentary style], [dramatic], [nervous]
- Scene sounds: [gunshot], [thunder in background] — only with v3
- Pauses: use ... (never [pause])""",
        "inworld_fixed": """AUDIO TAGS (Inworld):
- One emotion tag per segment, placed first: [happy], [sad], [angry], [surprised], [fearful], [laughing], [whispering]
- Sound tags anywhere: [breathe], [sigh], [cough], [laugh], [yawn]
- Pauses: <break time="500ms" />""",
        "none": "No audio tags. Use ... for pauses.",
    }

    return (
        base
        + "\n"
        + format_additions.get(episode_format, format_additions["narrative_dramatic"])
        + "\n"
        + tag_additions.get(tag_mode, tag_additions["none"])
    )


async def run_script(episode: Episode, claude: ClaudeClient) -> dict:
    """
    Generate complete script: outline → 3 acts → hook selection.

    Args:
        episode: Episode object with topic, format, language, etc.
        claude: Claude API client

    Returns:
        dict with keys: script_path (str), transcript_path (str)
    """
    work_dir = Path(episode.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Load research
    research_path = work_dir / "research_summary.md"
    research = research_path.read_text(encoding="utf-8") if research_path.exists() else ""

    target_words = episode.target_length_minutes * WORDS_PER_MINUTE
    tag_mode = _get_tag_mode(episode.tts_provider, episode.elevenlabs_model)
    system_prompt = _get_system_prompt(episode.episode_format, tag_mode, episode.language)

    chat_context = (
        f"\n\nProduction context from brainstorming:\n{episode.chat_context}"
        if episode.chat_context
        else ""
    )

    # Step 1: Generate outline
    log.info("script.outline_start", topic=episode.topic)
    outline = await _generate_outline(
        episode, research, target_words, claude, system_prompt, chat_context
    )

    # Step 2: Generate 3 acts sequentially
    acts = []
    act_history = []
    for act_num in range(1, 4):
        act_words = int(target_words * ACT_RATIOS[act_num - 1])
        log.info("script.act_start", act=act_num, target_words=act_words)
        act = await _generate_act(
            episode=episode,
            act_num=act_num,
            act_words=act_words,
            outline=outline,
            previous_acts=act_history,
            research=research,
            claude=claude,
            system_prompt=system_prompt,
            chat_context=chat_context,
        )
        acts.append(act)
        act_history.append(act)

    # Build initial script
    title = outline.get("title", episode.topic)
    script = {
        "episode_id": episode.id,
        "title": title,
        "language": episode.language,
        "acts": acts,
        "music_cues": outline.get("music_cues", []),
    }

    # Step 3: Hook selection + opening segments
    log.info("script.hook_start")
    script = await _select_hooks(script, claude, system_prompt, episode=episode, tag_mode=tag_mode)

    # Save files
    script_path = work_dir / "script.json"
    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    transcript = _build_transcript(script)
    transcript_path = work_dir / "transcript.txt"
    transcript_path.write_text(transcript, encoding="utf-8")

    log.info("script.complete", title=title, acts=len(acts))
    return {"script_path": str(script_path), "transcript_path": str(transcript_path)}


async def _generate_outline(
    episode: Episode,
    research: str,
    target_words: int,
    claude: ClaudeClient,
    system_prompt: str,
    chat_context: str,
) -> dict:
    """Generate episode outline with title, act structure, and characters."""
    prompt = f"""Create an outline for a {episode.target_length_minutes}-minute documentary about: {episode.topic}

Target: {target_words} words total (Act 1: {int(target_words*0.25)}, Act 2: {int(target_words*0.48)}, Act 3: {int(target_words*0.27)})
Language: {episode.language}
Format: {episode.episode_format}
{chat_context}

RESEARCH SUMMARY:
{research[:6000]}

Respond with JSON:
{{
  "title": "Short catchy title (max 6 words)",
  "act_titles": ["Act 1 title", "Act 2 title", "Act 3 title"],
  "characters": [{{"name": "...", "role_type": "...", "gender": "male|female"}}],
  "act_synopses": ["Act 1 synopsis", "Act 2 synopsis", "Act 3 synopsis"],
  "music_cues": []
}}"""

    content, _, _ = await claude.chat(
        system=system_prompt,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
    )
    try:
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception as e:
        log.warning("script.outline_parse_failed", error=str(e))
    return {
        "title": episode.topic,
        "act_titles": ["Akt 1", "Akt 2", "Akt 3"],
        "characters": [],
        "act_synopses": ["", "", ""],
        "music_cues": [],
    }


async def _generate_act(
    episode: Episode,
    act_num: int,
    act_words: int,
    outline: dict,
    previous_acts: list[dict],
    research: str,
    claude: ClaudeClient,
    system_prompt: str,
    chat_context: str,
) -> dict:
    """Generate a single act with all its segments."""
    prev_summary = ""
    if previous_acts:
        prev_summary = "PREVIOUS ACTS WRITTEN SO FAR:\n"
        for pa in previous_acts:
            segs = pa.get("segments", [])[:3]
            prev_summary += f"\nAct {pa.get('number')}: {pa.get('title','')}\n"
            for s in segs:
                prev_summary += f"  {s.get('speaker','')}: {s.get('text','')[:100]}...\n"

    synopsis = (
        outline.get("act_synopses", ["", "", ""])[act_num - 1]
        if len(outline.get("act_synopses", [])) >= act_num
        else ""
    )
    characters = outline.get("characters", [])
    char_list = "\n".join(
        f"- {c['name']} ({c.get('role_type','')}, {c.get('gender','')})" for c in characters
    )

    prompt = f"""Write Act {act_num} of the documentary: {outline.get('title', episode.topic)}

Act {act_num} title: {outline.get('act_titles', ['Akt 1','Akt 2','Akt 3'])[act_num-1]}
Synopsis: {synopsis}
Target words: {act_words}
Characters:
{char_list}
{prev_summary}
{chat_context}

RESEARCH:
{research[:5000]}

Return JSON for this act only:
{{
  "number": {act_num},
  "title": "...",
  "segments": [
    {{"id": "act{act_num}_seg000", "type": "speech", "speaker": "...", "text": "...", "background_music": false, "song_break": false}},
    ...
  ]
}}"""

    content, _, _ = await claude.chat(
        system=system_prompt,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=6000,
        stream=True,
    )
    try:
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if m:
            act = json.loads(m.group())
            act["number"] = act_num
            # Normalize segment IDs to sequential — Claude sometimes skips numbers
            for i, seg in enumerate(act.get("segments", [])):
                seg["id"] = f"act{act_num}_seg{i:03d}"
            return act
        else:
            log.error("script.act_no_json_match", act=act_num)
    except Exception as e:
        log.error("script.act_parse_failed", act=act_num, error=str(e))
    return {"number": act_num, "title": f"Akt {act_num}", "segments": []}


_WELCOME_TEMPLATES = {
    "sv": "Välkommen till {branding} som idag handlar om {topic}.",
    "en": "Welcome to {branding} — today we explore {topic}.",
    "de": "Willkommen bei {branding} — heute sprechen wir über {topic}.",
    "fr": "Bienvenue dans {branding} — aujourd'hui, {topic}.",
    "es": "Bienvenido a {branding} — hoy exploramos {topic}.",
    "it": "Benvenuti a {branding} — oggi esploriamo {topic}.",
    "nl": "Welkom bij {branding} — vandaag over {topic}.",
    "pl": "Witamy w {branding} — dziś o {topic}.",
}


async def _select_hooks(
    script: dict,
    claude: ClaudeClient,
    system_prompt: str,
    episode: Episode | None = None,
    tag_mode: str = "none",
) -> dict:
    """
    Identify 2-4 hook segments from acts 2-3.
    Rewrite them in-place to be shorter and self-contained.
    Copy as references to beginning of act 1.
    Hook copies share audio_path with originals — TTS skips them.
    Always inserts opening_summary and opening_welcome after hooks.
    """
    # ── Opening segments (always generated when episode is provided) ──────────
    opening_segments: list[dict] = []
    hook_segments: list[dict] = []

    if episode and script.get("acts"):
        branding = (
            "[language: english] A-I Documentaries[/language]"
            if tag_mode == "v3_freeform"
            else "A-I Documentaries"
        )
        narrator = "Berättare" if episode.language == "sv" else "Narrator"
        lang = episode.language

        # Prepare both prompts
        acts_2_3_segs = [
            seg
            for act in script["acts"]
            if act["number"] in (2, 3)
            for seg in act.get("segments", [])
            if seg.get("text")
        ]

        summary_prompt = (
            f"Write ONE compelling sentence that teases the story of '{episode.topic}' "
            f"without revealing the outcome. Language: {lang.upper()}. End with '...' to build suspense. "
            f"Write exactly one complete sentence. Do not cut off mid-word. "
            f"Return the sentence only, no quotes."
        )

        hooks_prompt = f"""You are selecting and rewriting hook segments for a documentary opening.

The opening needs 2-4 dramatic clips that throw the listener IN MEDIAS RES — no context, no introduction.
Select from acts 2-3 only. Prefer witnesses/participants over analysts.
Most dramatic segment first.

For each selected segment, rewrite the text to be:
1. Shorter and self-contained (works without surrounding context)
2. Still flows naturally in its original position in the act
3. Maximum 1-2 sentences. Extremely short — a punchy fragment or one cliffhanger sentence.
4. Each hook must be under 30 words.

Current acts 2-3 segments:
{json.dumps(acts_2_3_segs[:30], ensure_ascii=False)}

Respond with JSON:
{{
  "hooks": [
    {{"original_id": "...", "rewritten_text": "..."}}
  ]
}}"""

        # Run both Claude calls concurrently
        summary_coro = claude.chat(
            system=system_prompt,
            messages=[{"role": "user", "content": summary_prompt}],
            max_tokens=160,
        )
        hooks_coro = claude.chat(
            system="You are a documentary podcast editor selecting opening hooks.",
            messages=[{"role": "user", "content": hooks_prompt}],
            max_tokens=2000,
        )

        try:
            (summary_result, hooks_result) = await asyncio.gather(
                summary_coro, hooks_coro, return_exceptions=True
            )
        except Exception as e:
            log.error("script.concurrent_generation_failed", error=str(e))
            summary_result = Exception("failed")
            hooks_result = Exception("failed")

        # Process summary result
        summary_text = ""
        if not isinstance(summary_result, Exception):
            try:
                summary_text, _, _ = summary_result
                summary_text = summary_text.strip().strip('"')
            except Exception:
                pass

        if summary_text:
            opening_segments.append({
                "id": "opening_summary",
                "type": "speech",
                "speaker": narrator,
                "text": summary_text,
                "background_music": False,
                "song_break": False,
            })

        welcome_text = _WELCOME_TEMPLATES.get(lang, _WELCOME_TEMPLATES["sv"]).format(
            branding=branding, topic=episode.topic
        )
        opening_segments.append({
            "id": "opening_welcome",
            "type": "speech",
            "speaker": narrator,
            "text": welcome_text,
            "background_music": False,
            "song_break": False,
        })

        # Process hooks result
        hooks_data = []
        if not isinstance(hooks_result, Exception):
            try:
                content, _, _ = hooks_result
                m = re.search(r"\{.*\}", content, re.DOTALL)
                hooks_data = json.loads(m.group()).get("hooks", []) if m else []
            except Exception as e:
                log.warning("script.hook_parse_failed", error=str(e))

        if acts_2_3_segs and hooks_data:
            seg_map = {seg["id"]: seg for act in script["acts"] for seg in act.get("segments", [])}
            for i, hook in enumerate(hooks_data[:4]):
                orig_id = hook.get("original_id")
                rewritten = hook.get("rewritten_text", "")
                if orig_id not in seg_map or not rewritten:
                    continue
                seg_map[orig_id]["text"] = rewritten
                orig = seg_map[orig_id]
                hook_segments.append({
                    "id": f"hook_{i:02d}",
                    "type": "speech",
                    "speaker": orig.get("speaker", ""),
                    "text": rewritten,
                    "voice_id": orig.get("voice_id"),
                    "audio_path": orig.get("audio_path"),
                    "background_music": False,
                    "song_break": False,
                    "_original_id": orig_id,
                })

    # ── Insert hooks + opening at beginning of act 1 ─────────────────────────
    if script["acts"] and (hook_segments or opening_segments):
        script["acts"][0]["segments"] = (
            hook_segments + opening_segments + script["acts"][0]["segments"]
        )

    log.info("script.hooks_added", count=len(hook_segments))
    return script


def _build_transcript(script: dict) -> str:
    """Build human-readable transcript from script."""
    lines = [f"# {script.get('title', 'Untitled')}\n"]
    for act in script.get("acts", []):
        lines.append(f"\n## Akt {act.get('number')} — {act.get('title', '')}\n")
        for seg in act.get("segments", []):
            speaker = seg.get("speaker", "")
            text = seg.get("text", "")
            if speaker and text:
                lines.append(f"**{speaker}:** {text}\n")
    return "\n".join(lines)
