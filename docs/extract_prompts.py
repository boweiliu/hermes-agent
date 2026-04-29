#!/usr/bin/env python3
"""Extract skill-learning prompts from Hermes Agent source into readable markdown.

Reads the Python source files referenced in docs/skill-learning-architecture.md,
extracts the prompt constants (string concatenations), evaluates them into plain
text, and writes a human-readable markdown document.

Usage:
    python docs/extract_prompts.py
    # Writes docs/prompts-skill-learning.md
"""

import ast
import os
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ── Prompt locations ──────────────────────────────────────────────────────────
# Each entry: (label, description, file_path, constant_name, line_start, line_end)
# line_start/line_end are 1-indexed and inclusive, matching the architecture doc.

PROMPTS = [
    (
        "Memory Review Prompt",
        "Triggers on the memory-only nudge. Instructs a forked background agent to "
        "scan the conversation for user persona/preference signals and save them via "
        "the memory tool.",
        "run_agent.py",
        "_MEMORY_REVIEW_PROMPT",
        3245, 3254,
    ),
    (
        "Skill Review Prompt",
        "Triggers on the skill-only nudge. Instructs a forked background agent to "
        "scan the conversation for learnable techniques, corrections, and workflow "
        "improvements, then update or create skills accordingly.",
        "run_agent.py",
        "_SKILL_REVIEW_PROMPT",
        3256, 3330,
    ),
    (
        "Combined Review Prompt (Memory + Skills)",
        "Triggers when both memory and skill nudges fire simultaneously. Covers both "
        "memory and skill review in a single pass.",
        "run_agent.py",
        "_COMBINED_REVIEW_PROMPT",
        3332, 3386,
    ),
    (
        "Curator Review Prompt",
        "Used by the weekly curator consolidation pass. Instructs a long-running "
        "forked agent to scan all agent-created skills, identify prefix clusters, "
        "and merge narrow skills into class-level umbrellas.",
        "agent/curator.py",
        "CURATOR_REVIEW_PROMPT",
        261, 354,
    ),
    (
        "Default Agent Identity",
        "Injected at the top of every system prompt. Defines the agent's persona.",
        "agent/prompt_builder.py",
        "DEFAULT_AGENT_IDENTITY",
        134, 142,
    ),
    (
        "Hermes Agent Help Guidance",
        "Injected into the system prompt. Tells the agent to load a self-referential "
        "skill when the user asks about Hermes Agent itself.",
        "agent/prompt_builder.py",
        "HERMES_AGENT_HELP_GUIDANCE",
        144, 148,
    ),
    (
        "Memory Guidance",
        "System prompt guidance on what to save to persistent memory and how to "
        "format memory entries (declarative facts, not directives).",
        "agent/prompt_builder.py",
        "MEMORY_GUIDANCE",
        150, 168,
    ),
    (
        "Session Search Guidance",
        "System prompt nudge to use session_search for cross-session context recall.",
        "agent/prompt_builder.py",
        "SESSION_SEARCH_GUIDANCE",
        170, 174,
    ),
    (
        "Skills Guidance",
        "System prompt guidance on when to create/update skills proactively.",
        "agent/prompt_builder.py",
        "SKILLS_GUIDANCE",
        176, 183,
    ),
    (
        "Skills System Prompt — Mandatory Loading Instruction",
        "Built dynamically by build_skills_system_prompt(). This is the static "
        "instructional wrapper around the <available_skills> index. Contains a "
        "variable (index_lines) so this is extracted as a template.",
        "agent/prompt_builder.py",
        "_SKILLS_SYSTEM_PROMPT_TEMPLATE",
        849, 876,
    ),
    (
        "skill_manage Tool Description (SKILL_MANAGE_SCHEMA)",
        "The LLM-facing description embedded in the tool's JSON schema. Tells the "
        "model when and how to create/update/delete skills.",
        "tools/skill_manager_tool.py",
        "SKILL_MANAGE_SCHEMA.description",
        768, 858,
    ),
]


def _extract_string_constant(filepath: Path, name: str, line_start: int, line_end: int) -> str:
    """Extract a Python string constant from source, handling concatenation."""
    lines = filepath.read_text().splitlines()
    # Grab the relevant slice (0-indexed)
    chunk = lines[line_start - 1 : line_end]
    source = "\n".join(chunk)

    # Special case: the inline system prompt template (not a standalone assignment)
    if name == "_SKILLS_SYSTEM_PROMPT_TEMPLATE":
        # Dedent first (it's inside a function body)
        source = textwrap.dedent(source)
        # The expression uses `+ "\n".join(index_lines) + "\n"` which isn't a
        # string literal.  Replace the whole join expression with a placeholder
        # string so ast.literal_eval can handle it.
        source = source.replace(
            '+ "\\n".join(index_lines) + "\\n"',
            ""  # drop the join entirely
        )
        # Inject the placeholder into the preceding line
        source = source.replace(
            '"<available_skills>\\n"',
            '"<available_skills>\\n{{SKILLS_INDEX}}\\n"',
        )
        # Wrap in a parseable assignment
        source = source.replace("result = (", "__extracted = (")

    # Special case: SKILL_MANAGE_SCHEMA — extract just the description value
    if "SKILL_MANAGE_SCHEMA" in name:
        # Find the description string within the dict literal
        desc_lines = []
        in_desc = False
        paren_depth = 0
        for line in chunk:
            stripped = line.strip()
            if '"description": (' in stripped or "'description': (" in stripped:
                in_desc = True
                paren_depth = 1
                # Take everything after the opening paren
                idx = stripped.index("(")
                rest = stripped[idx + 1 :].strip()
                if rest:
                    desc_lines.append(rest)
                continue
            if in_desc:
                if stripped.startswith("),") or stripped == ")":
                    # closing paren of the description
                    break
                desc_lines.append(stripped)
                paren_depth += stripped.count("(") - stripped.count(")")
                if paren_depth <= 0:
                    break
        source = "__extracted = (\n" + "\n".join(desc_lines) + "\n)"

    # For regular constants, rename to avoid class-attribute issues
    if name.startswith("_") and "__extracted" not in source:
        source = source.replace(f"    {name} = (", f"__extracted = (")
    elif "CURATOR_REVIEW_PROMPT" in name:
        source = source.replace("CURATOR_REVIEW_PROMPT = (", "__extracted = (")
    elif "__extracted" not in source:
        source = source.replace(f"{name} = (", "__extracted = (")

    # Dedent source in case it's inside a class/function body
    source = textwrap.dedent(source)

    # Handle f-strings: strip the f prefix and resolve known placeholders
    source = source.replace('f"', '"').replace("f'", "'")
    source = source.replace("{display_hermes_home()}", "~/.hermes")

    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as e:
        return f"[PARSE ERROR at {filepath.name}:{line_start}-{line_end}: {e}]"

    # Walk the AST to find the assignment and evaluate the string
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__extracted":
                    try:
                        value = ast.literal_eval(node.value)
                        if isinstance(value, str):
                            return value
                    except (ValueError, TypeError) as e:
                        return f"[EVAL ERROR: {e}]"

    return f"[NOT FOUND: {name} in {filepath.name}:{line_start}-{line_end}]"


def main():
    output_lines = []
    output_lines.append("# Hermes Agent — Skill Learning Prompts Reference")
    output_lines.append("")
    output_lines.append(
        "Human-readable rendering of every LLM prompt that drives the skill-learning "
        "loop. Auto-generated by `docs/extract_prompts.py` from the Python source."
    )
    output_lines.append("")
    output_lines.append(
        "Architecture context: see [docs/skill-learning-architecture.md](skill-learning-architecture.md)."
    )
    output_lines.append("")
    output_lines.append("---")
    output_lines.append("")

    for i, (label, description, rel_path, const_name, lstart, lend) in enumerate(PROMPTS, 1):
        filepath = ROOT / rel_path
        text = _extract_string_constant(filepath, const_name, lstart, lend)

        output_lines.append(f"## {i}. {label}")
        output_lines.append("")
        output_lines.append(f"**Source:** `{rel_path}:{lstart}-{lend}` — constant `{const_name}`")
        output_lines.append("")
        output_lines.append(f"**Purpose:** {description}")
        output_lines.append("")
        output_lines.append("**Prompt text:**")
        output_lines.append("")
        # Render as a blockquote for readability
        for paragraph in text.split("\n"):
            if paragraph.strip():
                output_lines.append(f"> {paragraph}")
            else:
                output_lines.append(">")
        output_lines.append("")
        output_lines.append("---")
        output_lines.append("")

    out_path = ROOT / "docs" / "prompts-skill-learning.md"
    out_path.write_text("\n".join(output_lines) + "\n")
    print(f"Wrote {out_path}")
    print(f"  {i} prompts extracted from {len(set(p[2] for p in PROMPTS))} source files.")


if __name__ == "__main__":
    main()
