"""Speech direction for adding audio tags to script segments."""

import json
from pathlib import Path
from typing import List
import structlog
from ..models.script import Script, Segment
from ..clients.claude import ClaudeClient

log = structlog.get_logger()

# Valid Inworld tags (all others are stripped)
INWORLD_VALID_EMOTION_TAGS = {
    "[happy]",
    "[sad]",
    "[angry]",
    "[surprised]",
    "[fearful]",
    "[disgusted]",
    "[laughing]",
    "[whispering]",
}
INWORLD_VALID_SOUND_TAGS = {
    "[breathe]",
    "[clear_throat]",
    "[cough]",
    "[laugh]",
    "[sigh]",
    "[yawn]",
}
ALL_INWORLD_TAGS = INWORLD_VALID_EMOTION_TAGS | INWORLD_VALID_SOUND_TAGS


async def direct_script(
    script: dict,
    voice_assignments: dict[str, str],
    claude: ClaudeClient,
    episode_id: str,
    work_dir: str,
    language: str = "sv",
) -> dict[str, str]:
    """
    Add ElevenLabs v3 freeform audio tags to each speech segment.
    Returns directed_text mapping: {segment_id: directed_text}
    Saves directed_text.json to work_dir.
    """
    segments_to_direct = []
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            if seg.get("type") == "speech" and seg.get("text"):
                segments_to_direct.append(seg)

    if not segments_to_direct:
        return {}

    system = f"""You are a speech direction expert for a documentary podcast using ElevenLabs v3 TTS.
Add expressive audio tags to each speech segment to enhance delivery.

RULES for ElevenLabs v3:
- Tags in [square brackets] are interpreted freely by v3 AI
- Use sparingly — only where it genuinely adds to the delivery
- Valid tag categories:
  - Tone: [documentary style], [calm], [sad], [dramatic], [nervous], [excited], [solemn]
  - Voice sounds: [sighs], [laughs softly], [clears throat], [breathes deeply]
  - Scene sounds (v3 only): [gunshot], [thunder in background], [door slams]
- Pauses: use ... (ellipsis) — NEVER [pause] tags
- Language: {language}
- Do NOT change the meaning or words — only add tags

Respond with JSON: {{"segment_id": "directed text with tags", ...}}"""

    # Send in batches of 20 segments
    directed = {}
    batch_size = 20

    for i in range(0, len(segments_to_direct), batch_size):
        batch = segments_to_direct[i : i + batch_size]
        batch_data = {
            seg["id"]: {
                "speaker": seg.get("speaker", ""),
                "text": seg.get("text", ""),
                "role_type": _guess_role_type(seg.get("speaker", ""), script),
            }
            for seg in batch
        }

        messages = [
            {
                "role": "user",
                "content": f"Add direction tags to these segments:\n{json.dumps(batch_data, ensure_ascii=False, indent=2)}",
            }
        ]
        content, _, _ = await claude.chat(
            system=system, messages=messages, max_tokens=4096
        )

        try:
            import re as _re2
            json_match = _re2.search(r"\{.*\}", content, _re2.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                for seg in batch:
                    sid = seg["id"]
                    val = parsed.get(sid)
                    if isinstance(val, str) and val.strip() and val.strip() not in ("{}", "[]"):
                        directed[sid] = val
                    else:
                        directed[sid] = seg.get("text", "")
        except (json.JSONDecodeError, AttributeError) as e:
            log.warning("speech_director.parse_failed", error=str(e))
            for seg in batch:
                directed[seg["id"]] = seg.get("text", "")

    # Save directed_text.json
    out_path = Path(work_dir) / "directed_text.json"
    out_path.write_text(
        json.dumps(directed, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    log.info("speech_director.complete", count=len(directed))
    return directed


async def direct_script_inworld(
    script: dict,
    work_dir: str,
    claude: ClaudeClient = None,
) -> dict[str, str]:
    """
    Add Inworld fixed-list emotion tags to segments via AI direction.
    Only valid Inworld tags are used — all others would be read literally.
    Falls back to passthrough if no claude client is supplied.
    Saves directed_text.json to work_dir.
    """
    import re as _re

    segments_to_direct = [
        seg
        for act in script.get("acts", [])
        for seg in act.get("segments", [])
        if seg.get("type") == "speech" and seg.get("text")
    ]

    directed: dict = {}

    if not segments_to_direct:
        pass
    elif claude is None:
        for seg in segments_to_direct:
            directed[seg["id"]] = seg.get("text", "")
    else:
        valid_tags = sorted(ALL_INWORLD_TAGS)
        system = (
            "You are adding optional Inworld TTS emotion tags to documentary podcast segments.\n"
            f"VALID TAGS (these exact strings only): {valid_tags}\n"
            "RULES:\n"
            "- Use sparingly — only when it meaningfully improves delivery\n"
            "- Narrator/berättare segments: NEVER add tags\n"
            "- Place tags at the start of the text or just before the emotional peak\n"
            "- Do NOT invent tags — only use tags from the list above\n"
            'Return JSON only: {"segment_id": "text with optional tag", ...}'
        )
        batch_size = 20
        for i in range(0, len(segments_to_direct), batch_size):
            batch = segments_to_direct[i : i + batch_size]
            batch_data = {
                seg["id"]: {"speaker": seg.get("speaker", ""), "text": seg.get("text", "")}
                for seg in batch
            }
            content, _, _ = await claude.chat(
                system=system,
                messages=[{"role": "user", "content": json.dumps(batch_data, ensure_ascii=False, indent=2)}],
                max_tokens=4096,
            )
            try:
                m = _re.search(r"\{.*\}", content, _re.DOTALL)
                if m:
                    parsed = json.loads(m.group())
                    for seg in batch:
                        sid = seg["id"]
                        val = parsed.get(sid)
                        # Only accept non-empty strings; reject dicts, None, "{}", etc.
                        if isinstance(val, str) and val.strip() and val.strip() not in ("{}", "[]"):
                            directed[sid] = val
                        else:
                            directed[sid] = seg.get("text", "")
            except Exception as e:
                log.warning("speech_director_inworld.parse_failed", error=str(e))
                for seg in batch:
                    directed[seg["id"]] = seg.get("text", "")

    out_path = Path(work_dir) / "directed_text.json"
    out_path.write_text(json.dumps(directed, indent=2, ensure_ascii=False), encoding="utf-8")
    return directed


async def direct_script_edge_tts(script: dict, work_dir: str) -> dict[str, str]:
    """Edge TTS: no tags, write plain text."""
    directed = {}
    for act in script.get("acts", []):
        for seg in act.get("segments", []):
            if seg.get("type") == "speech" and seg.get("text"):
                directed[seg["id"]] = seg.get("text", "")

    out_path = Path(work_dir) / "directed_text.json"
    out_path.write_text(
        json.dumps(directed, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return directed


def _guess_role_type(speaker: str, script: dict) -> str:
    """Try to guess role_type from speaker name in script context."""
    return "narrator" if speaker.lower() in ("narrator", "berättare") else "witness"
