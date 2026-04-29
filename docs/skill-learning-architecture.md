# Skill Compounding & Learning Architecture

How Hermes Agent turns session experience into reusable procedural knowledge.

---

## Overview

Three mechanisms drive skill learning, operating at different timescales:

1. **Background Review** — per-session learning after each conversation turn
2. **Curator** — periodic (weekly) consolidation of narrow skills into class-level umbrellas
3. **System Prompt Skills Index** — inline skill loading and mid-task patching

Together they form a loop:

```
Session N:  User task -> agent loads matching skills -> discovers new knowledge/corrections
                |
            Background review (per-turn nudge) -> patches existing skills OR creates new ones
                |
Session N+K: Curator runs (weekly) -> merges narrow skills into class-level umbrellas
                |
Session N+M: Agent loads the now-enriched umbrella skill -> starts with compounded knowledge
```

---

## 1. Background Review (Per-Session Learning)

### Trigger

Two counters gate when a background review fires:

- **Skill nudge:** `_iters_since_skill` counts tool-calling iterations within a turn. When it reaches `_skill_nudge_interval` (default **10**, configurable via `skills.creation_nudge_interval` in config), a skill review fires.
  - Counter increment: `run_agent.py:10481-10483`
  - Threshold check: `run_agent.py:13462-13468`
  - Config loading: `run_agent.py:1756-1760`

- **Memory nudge:** `_turns_since_memory` counts user turns. Fires at `_memory_nudge_interval` (default **10**, configurable via `memory.nudge_interval`).
  - Counter increment: `run_agent.py:10200-10206`

Both counters reset to zero after firing. The review only runs if the turn completed normally (not interrupted) and produced a final response (`run_agent.py:13479`).

### Mechanism

`_spawn_background_review()` (`run_agent.py:3451-3569`) spawns a **forked AIAgent** in a daemon thread:

- **Input:** Full conversation history (`messages_snapshot`) + a review prompt appended as the next user turn
- **Tools available:** Only `memory` + `skills` toolsets (`run_agent.py:3516`)
- **Max iterations:** 8 (`run_agent.py:3507`)
- **Runtime:** Inherits the parent agent's provider, model, API key, base URL, and credential pool so auth works identically
- **Isolation:** stdout/stderr redirected to `/dev/null`; dangerous-command approval auto-denies; nudge intervals set to 0 to prevent recursive spawning

### Review Prompts

Three prompts, selected based on which triggers fired (`run_agent.py:3467-3472`):

#### `_SKILL_REVIEW_PROMPT` (`run_agent.py:3256-3330`)

Skill-only review. Instructs the forked agent to:

**Signals to look for (any one warrants action):**
- User corrected style, tone, format, legibility, verbosity — embed the lesson in the governing skill
- User corrected workflow, approach, or sequence — encode as a pitfall or explicit step
- Non-trivial technique, fix, workaround, or debugging path emerged
- A loaded/consulted skill turned out wrong, missing a step, or outdated

**Preference order for updates:**
1. **Update a currently-loaded skill** — check what was loaded via `/skill-name` or `skill_view` in the conversation; if one covers the learning, patch it first
2. **Update an existing umbrella** — via `skills_list` + `skill_view` to find the right one
3. **Add a support file** under an existing umbrella via `skill_manage(action='write_file')`:
   - `references/<topic>.md` — session-specific detail, condensed knowledge banks, API docs excerpts, domain notes
   - `templates/<name>.<ext>` — starter files meant to be copied and modified
   - `scripts/<name>.<ext>` — statically re-runnable actions (verification scripts, fixture generators, probes)
4. **Create a new class-level umbrella skill** — only when nothing existing covers the class. Name must be at the class level, not a PR number, error string, feature codename, or session artifact

**Key design principle:** User-preference corrections belong in the SKILL.md body, not just in memory. Memory captures "who the user is"; skills capture "how to do this class of task for this user."

#### `_COMBINED_REVIEW_PROMPT` (`run_agent.py:3332-3386`)

Both memory + skills in one pass. Used when both nudge triggers fire simultaneously. Same skill guidance as above, plus memory guidance for saving user persona, preferences, and behavioral expectations.

#### `_MEMORY_REVIEW_PROMPT` (`run_agent.py:3245-3254`)

Memory-only. Saves user persona, desires, preferences, personal details, and expectations about agent behavior.

### Output

The forked agent calls `skill_manage` (create/patch/edit/write_file) and `memory` tools directly against the shared stores. Results are scanned by `_summarize_background_review_actions()` (`run_agent.py:3389-3449`) and surfaced to the user as a compact summary line, e.g.:

```
  💾 Skill 'python-debugging' updated · Memory updated
```

The summary is also delivered via `background_review_callback` for gateway platforms (`run_agent.py:3545-3549`).

---

## 2. Curator (Periodic Consolidation)

### Trigger

`maybe_run_curator()` (`agent/curator.py:851-869`) is checked at session start. All gates must pass:

- `curator.enabled` config — default **ON** (`agent/curator.py:129-132`)
- Not paused (`agent/curator.py:105-106`)
- `last_run_at` is missing or older than `interval_hours` — default **168 hours (7 days)** (`agent/curator.py:180-207`)
- Agent idle for at least `min_idle_hours` — default **2 hours** (`agent/curator.py:143-148`)

### Mechanism

`run_curator_review()` (`agent/curator.py:592-714`) executes two phases:

#### Phase 1: Automatic State Transitions (No LLM)

`apply_automatic_transitions()` (`agent/curator.py:214-254`) walks every agent-created skill and applies time-based lifecycle rules:

| Condition | Transition |
|-----------|------------|
| Unused > `stale_after_days` (default 30) | `active` -> `stale` |
| Unused > `archive_after_days` (default 90) | any -> `archived` (moved to `~/.hermes/skills/.archive/`) |
| Recently used while stale | `stale` -> `active` (reactivated) |

Pinned skills are exempt from all transitions. The "unused" anchor is `last_used_at`, falling back to `created_at` for never-used skills.

#### Phase 2: LLM Consolidation Pass

Spawns a forked `AIAgent` with `max_iterations=9999` (`agent/curator.py:789`).

**Input:** `CURATOR_REVIEW_PROMPT` (`agent/curator.py:261-354`) + candidate list from `_render_candidate_list()` (`agent/curator.py:573-589`).

The candidate list includes all agent-created skills (never bundled or hub-installed) with their usage stats:

```
Agent-created skills (42):
- hermes-config-setup  state=active  pinned=no  use=5  view=12  patches=2  last_used=2026-04-15T...
- pr-review-salvage    state=stale   pinned=no  use=0  view=1   patches=0  last_used=never
...
```

**The curator prompt instructs umbrella-building consolidation:**

1. Scan the full candidate list. Identify **prefix clusters** (skills sharing a first word or domain keyword, e.g. `hermes-config-*`, `gateway-*`, `python-*`)
2. For each cluster with 2+ members, ask "what is the umbrella class these skills all serve?"
3. Three consolidation methods:
   - **Merge into existing umbrella** — one skill is already broad enough; patch it to add subsections for siblings, then archive siblings
   - **Create a new umbrella** — no existing member is broad enough; `skill_manage(action='create')` a new class-level skill, archive absorbed siblings
   - **Demote to support files** — move narrow-but-valuable content into `references/`, `templates/`, or `scripts/` under the umbrella, then archive the old sibling

**Hard rules:**
- Never touch bundled or hub-installed skills
- Never delete — only archive (archives are recoverable)
- Never touch pinned skills
- Don't use usage counters as a reason to skip consolidation (counters are often zero on new skills)
- Don't reject consolidation because "each skill has a distinct trigger" — the bar is whether a human maintainer would write N separate skills or one skill with N subsections

**Available tools:** `skills_list`, `skill_view`, `skill_manage` (patch/create/write_file), `terminal`

**Output:** The curator writes per-run reports to `~/.hermes/logs/curator/{YYYYMMDD-HHMMSS}/`:
- `run.json` — machine-readable full record (before/after diff, tool calls, state transitions)
- `REPORT.md` — human-readable summary

State is persisted to `~/.hermes/skills/.curator_state` (`agent/curator.py:49-96`).

### Provenance Filtering

The curator only operates on **agent-created skills** — determined by exclusion (`tools/skill_usage.py:106-135`):

- Read `~/.hermes/skills/.bundled_manifest` — skills seeded from the bundled repo
- Read `~/.hermes/skills/.hub/lock.json` — skills installed via the Skills Hub
- Everything else in `~/.hermes/skills/` is agent-created and eligible for curation

---

## 3. System Prompt Skills Index (Skill Loading & Inline Learning)

### How Skills Enter the Prompt

`build_skills_system_prompt()` (`agent/prompt_builder.py:654-885`) builds a compact skills index injected into every system prompt. Two-layer cache:

1. **In-process LRU dict** keyed by `(skills_dir, tools, toolsets, platform, disabled_set)`
2. **Disk snapshot** (`~/.hermes/.skills_prompt_snapshot.json`) validated by mtime/size manifest — survives process restarts

The index lists all skill names + descriptions grouped by category:

```
<available_skills>
  devops:
    - docker-compose-debugging: Debug and fix Docker Compose issues
    - kubernetes-rollouts: Manage K8s deployment rollouts
  python:
    - python-debugging: Debug Python applications
    - pytest-patterns: Testing patterns and fixtures
</available_skills>
```

### Mandatory Loading Instruction

The system prompt text (`agent/prompt_builder.py:849-876`) mandates:

> "Before replying, scan the skills below. If a skill matches or is even partially relevant to your task, you MUST load it with skill_view(name) and follow its instructions. Err on the side of loading — it is always better to have context you don't need than to miss critical steps, pitfalls, or established workflows."

It also instructs inline learning:

> "If a skill you loaded was missing steps, had wrong commands, or needed pitfalls you discovered, update it before finishing."

### Complementary Guidance

`SKILLS_GUIDANCE` (`agent/prompt_builder.py:176-183`):

> "After completing a complex task (5+ tool calls), fixing a tricky error, or discovering a non-trivial workflow, save the approach as a skill with skill_manage so you can reuse it next time."

`SKILL_MANAGE_SCHEMA` description (`tools/skill_manager_tool.py:773-790`):

> "Create when: complex task succeeded (5+ calls), errors overcome, user-corrected approach worked, non-trivial workflow discovered, or user asks you to remember a procedure."
> "Update when: instructions stale/wrong, OS-specific failures, missing steps or pitfalls found during use."

---

## Skill CRUD Operations

`skill_manage()` (`tools/skill_manager_tool.py:692-761`) dispatches six actions:

| Action | Purpose |
|--------|---------|
| `create` | New skill — SKILL.md + directory structure in `~/.hermes/skills/` |
| `edit` | Full SKILL.md rewrite (major overhauls) |
| `patch` | Targeted find-and-replace within SKILL.md or supporting files (preferred for fixes) |
| `delete` | Remove a skill entirely |
| `write_file` | Add/overwrite a supporting file under `references/`, `templates/`, `scripts/`, or `assets/` |
| `remove_file` | Remove a supporting file |

All write actions:
- Validate YAML frontmatter (must have `name` and `description`)
- Check content size limits (100K chars for SKILL.md, 1 MiB per supporting file)
- Refuse writes to pinned skills
- Optionally run security scan (when `skills.guard_agent_created` is enabled)
- Use atomic writes (tempfile + `os.replace`)
- Bump `patch_count` in usage telemetry on success
- Clear the skills system prompt cache so the index reflects changes immediately

---

## Usage Telemetry

`tools/skill_usage.py` tracks per-skill metadata in `~/.hermes/skills/.usage.json`:

| Field | Updated by |
|-------|-----------|
| `use_count` / `last_used_at` | `bump_use()` — when a skill is loaded into the prompt path |
| `view_count` / `last_viewed_at` | `bump_view()` — when `skill_view()` succeeds |
| `patch_count` / `last_patched_at` | `bump_patch()` — when `skill_manage` mutates a skill |
| `state` | `set_state()` — lifecycle transitions (active/stale/archived) |
| `pinned` | `set_pinned()` — opt-out from auto-transitions |
| `created_at` | Set once on first record creation |

Only agent-created skills get recorded. Bundled and hub-installed skills are excluded to keep the sidecar focused on what the curator manages.

---

## File Reference

| Component | File | Lines |
|-----------|------|-------|
| Background review prompts | `run_agent.py` | 3245-3386 |
| Background review spawn | `run_agent.py` | 3451-3569 |
| Review action summarizer | `run_agent.py` | 3389-3449 |
| Skill nudge counter increment | `run_agent.py` | 10481-10483 |
| Skill nudge threshold check | `run_agent.py` | 13462-13468 |
| Skill nudge config loading | `run_agent.py` | 1756-1760 |
| Memory nudge counter | `run_agent.py` | 10200-10206 |
| Curator orchestrator | `agent/curator.py` | 592-714 |
| Curator LLM review runner | `agent/curator.py` | 717-844 |
| Curator review prompt | `agent/curator.py` | 261-354 |
| Auto state transitions | `agent/curator.py` | 214-254 |
| Curator config accessors | `agent/curator.py` | 113-164 |
| Candidate list renderer | `agent/curator.py` | 573-589 |
| Run report writer | `agent/curator.py` | 372-566 |
| Skill CRUD tool | `tools/skill_manager_tool.py` | 692-761 |
| Skill CRUD schema | `tools/skill_manager_tool.py` | 768-858 |
| Skills list tool | `tools/skills_tool.py` | 674-739 |
| Skill view tool | `tools/skills_tool.py` | 849-1391 |
| Skills system prompt builder | `agent/prompt_builder.py` | 654-885 |
| Skills guidance constants | `agent/prompt_builder.py` | 176-183 |
| Memory guidance constants | `agent/prompt_builder.py` | 150-168 |
| Agent identity prompt | `agent/prompt_builder.py` | 134-142 |
| Usage telemetry sidecar | `tools/skill_usage.py` | 1-457 |
| Provenance filtering | `tools/skill_usage.py` | 64-162 |
| Archive/restore | `tools/skill_usage.py` | 331-435 |
