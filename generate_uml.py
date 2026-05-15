#!/usr/bin/env python3
"""Generate UML activity diagram for the AI Documentaries pipeline.

Writes uml_pipeline.dot and renders uml_pipeline.svg if graphviz is installed.
Install graphviz: https://graphviz.org/download/
"""
import subprocess
import sys
from pathlib import Path

DOT_CONTENT = """\
digraph pipeline {
    rankdir=TB;
    graph [fontname="Helvetica", bgcolor="white"];
    node  [fontname="Helvetica", fontsize=11];
    edge  [fontname="Helvetica", fontsize=9];

    // ── Start / End ──────────────────────────────────────────────────────────
    CREATED   [label="CREATED",   shape=ellipse, style=filled, fillcolor="#93C5FD"];
    COMPLETED [label="COMPLETED", shape=ellipse, style=filled, fillcolor="#86EFAC"];
    FAILED    [label="FAILED",    shape=ellipse, style=filled, fillcolor="#FCA5A5"];

    // ── Pipeline states ───────────────────────────────────────────────────────
    RESEARCHING        [label="RESEARCHING\\nresearch_cli.py + Claude",     shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    RESEARCH_DONE      [label="RESEARCH_DONE",                              shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    SCRIPTING          [label="SCRIPTING\\noutline → 3 acts → hooks",       shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    SCRIPT_DONE        [label="SCRIPT_DONE",                                shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    VALIDATING         [label="VALIDATING\\nword count · structure · sv/en", shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    VALIDATED          [label="VALIDATED",                                  shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    FACT_CHECKING      [label="FACT_CHECKING\\nClaude vs research_summary",  shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    FACT_CHECKED       [label="FACT_CHECKED",                               shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    GENERATING_VOICES  [label="GENERATING_VOICES\\nVoice Design + publish",  shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    VOICES_DONE        [label="VOICES_DONE",                                shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    GENERATING_TTS     [label="GENERATING_TTS\\nEL / Inworld / Edge TTS",   shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    TTS_DONE           [label="TTS_DONE",                                   shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    GENERATING_SFX     [label="GENERATING_SFX\\nEL Sound Generation 3–6",   shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    SFX_DONE           [label="SFX_DONE",                                   shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    GENERATING_MUSIC   [label="GENERATING_MUSIC\\nintro/bg/trans/outro/song",shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    MUSIC_DONE         [label="MUSIC_DONE",                                 shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    MIXING_AUDIO       [label="MIXING_AUDIO\\nminiaudio + audioop ducking",  shape=box, style="rounded,filled", fillcolor="#E0E7FF"];
    MIX_DONE           [label="MIX_DONE",                                   shape=box, style="rounded,filled", fillcolor="#F1F5F9"];
    EXPORTING          [label="EXPORTING\\nshownotes · metadata · cleanup",  shape=box, style="rounded,filled", fillcolor="#E0E7FF"];

    // ── Happy path ────────────────────────────────────────────────────────────
    CREATED           -> RESEARCHING;
    RESEARCHING       -> RESEARCH_DONE;
    RESEARCH_DONE     -> SCRIPTING;
    SCRIPTING         -> SCRIPT_DONE;
    SCRIPT_DONE       -> VALIDATING;
    VALIDATING        -> VALIDATED;
    VALIDATED         -> FACT_CHECKING;
    FACT_CHECKING     -> FACT_CHECKED;
    FACT_CHECKED      -> GENERATING_VOICES;
    GENERATING_VOICES -> VOICES_DONE;
    VOICES_DONE       -> GENERATING_TTS;
    GENERATING_TTS    -> TTS_DONE;
    TTS_DONE          -> GENERATING_SFX  [label="include_sfx"];
    TTS_DONE          -> SFX_DONE        [label="skip sfx", style=dashed];
    GENERATING_SFX    -> SFX_DONE;
    SFX_DONE          -> GENERATING_MUSIC [label="include_music"];
    SFX_DONE          -> MUSIC_DONE       [label="skip music", style=dashed];
    GENERATING_MUSIC  -> MUSIC_DONE;
    MUSIC_DONE        -> MIXING_AUDIO;
    MIXING_AUDIO      -> MIX_DONE;
    MIX_DONE          -> EXPORTING;
    EXPORTING         -> COMPLETED;

    // ── Error path (any step → FAILED) ───────────────────────────────────────
    RESEARCHING SCRIPTING VALIDATING FACT_CHECKING
    GENERATING_VOICES GENERATING_TTS GENERATING_SFX
    GENERATING_MUSIC MIXING_AUDIO EXPORTING
        -> FAILED [style=dashed, color="#EF4444", constraint=false];
}
"""


def main() -> None:
    dot_path = Path("uml_pipeline.dot")
    svg_path = Path("uml_pipeline.svg")

    dot_path.write_text(DOT_CONTENT, encoding="utf-8")
    print(f"Written: {dot_path}")

    try:
        result = subprocess.run(
            ["dot", "-Tsvg", str(dot_path), "-o", str(svg_path)],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            print(f"Rendered: {svg_path}")
        else:
            print(f"graphviz error: {result.stderr.strip()}")
            _print_install_hint()
    except FileNotFoundError:
        print("graphviz not found.")
        _print_install_hint()


def _print_install_hint() -> None:
    print("Install graphviz from https://graphviz.org/download/ then run:")
    print("  dot -Tsvg uml_pipeline.dot -o uml_pipeline.svg")


if __name__ == "__main__":
    main()
