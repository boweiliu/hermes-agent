# Skills, Memory, and skill_manage — Deep Investigation

Investigation of how Hermes Agent's learning subsystems work: skills, memory,
and the autonomous skill creation mechanism.

---

## Architecture Overview

Three subsystems give the agent persistent learning across sessions:

| Subsystem | Purpose | Storage | Char Limit |
|-----------|---------|---------|------------|
| **Memory** | Declarative facts about user & environment | `~/.hermes/memories/MEMORY.md`, `USER.md` | 2,200 / 1,375 |
| **Skills** | Procedural knowledge — "how to do X" | `~/.hermes/skills/<category>/<name>/SKILL.md` | 100,000 |
| **Skill Manage** | CRUD operations on skill library | N/A (tool) | — |

All three share a common design principle: **foreground prompt guidance** tells
the LLM when to use them, and a **background review agent** autonomously
creates/updates them after complex turns.

---

## 1. Memory Tool

### Tool Schema

- **Name:** `memory`
- **Toolset:** `memory`
- **Parameters:**
  - `action` (required): `"add"` | `"replace"` | `"remove"`
  - `target` (required): `"memory"` | `"user"`
  - `content` (optional): Entry text (required for add/replace)
  - `old_text` (optional): Substring to match for replace/remove

### Actions

| Action | Behavior |
|--------|----------|
| `add` | Append new entry. Rejects duplicates, empty content, over-limit. |
| `replace` | Find entry by `old_text` substring, replace with `content`. Rejects ambiguous matches. |
| `remove` | Find entry by `old_text` substring, delete it. Rejects ambiguous matches. |

### Storage Format

Entries stored in markdown, separated by `\n§\n`:

```
User's project is a Rust web service using Axum + SQLx
§
This machine runs Ubuntu 22.04, Docker installed
§
User prefers concise responses
```

Written atomically (temp file + `os.replace()`), file-locked for concurrency.

### System Prompt Injection

Memory is injected as a **frozen snapshot** captured at session start. Mid-session
writes update disk immediately but NOT the system prompt (preserves LLM prefix cache).

Rendered format:
```
══════════════════════════════════════════════
MEMORY (your personal notes) [67% — 1,474/2,200 chars]
══════════════════════════════════════════════
User's project is a Rust web service...
§
This machine runs Ubuntu 22.04...
```

### Prompt Guidance

From `prompt_builder.py` `MEMORY_GUIDANCE` (line 150):

> Save durable facts using the memory tool: user preferences, environment
> details, tool quirks, and stable conventions.
>
> Do NOT save task progress, session outcomes, completed-work logs, or
> temporary TODO state to memory; use session_search to recall those from
> past transcripts.
>
> Write memories as declarative facts, not instructions to yourself.
> 'User prefers concise responses' -- 'Always respond concisely' X.
> Procedures and workflows belong in skills, not memory.

### Security

Content scanned before save for:
- Prompt injection ("ignore previous instructions", "system prompt override")
- Exfiltration (`curl` with `$API_KEY`, `cat .env`)
- Backdoors (`authorized_keys`, `~/.ssh`)
- Invisible unicode (zero-width chars, directional overrides)

### Implementation

- **File:** `tools/memory_tool.py`
- **Class:** `MemoryStore` — manages both MEMORY.md and USER.md
- **Integration:** `MemoryManager` notifies external providers (e.g. Honcho) of writes

---

## 2. Skills System

### Skill Directory Layout

```
~/.hermes/skills/
  mlops/
    training/
      axolotl/
        SKILL.md              # Main instructions (required)
        references/           # Knowledge banks, API docs, session notes
          api.md
        templates/            # Starter files to copy/modify
          config.yaml
        scripts/              # Re-runnable helper scripts
          validate.py
        assets/               # Other supplementary files
      DESCRIPTION.md          # Category-level description (optional)
  devops/
    docker/
      SKILL.md
  .usage.json                 # Telemetry sidecar
```

### SKILL.md Format

```markdown
---
name: my-skill
description: Brief description (shown in skills index)
version: 1.0.0
author: Name
platforms: [macos, linux]     # Optional — omit for all platforms
metadata:
  hermes:
    tags: [Category, Keywords]
    related_skills: [other-skill]
    requires_toolsets: [web]
    requires_tools: [web_search]
    fallback_for_toolsets: [browser]
required_environment_variables:
  - name: MY_API_KEY
    prompt: "Enter your API key"
    help: "https://example.com"
required_credential_files:
  - path: oauth_token.json
    description: "OAuth2 token file"
---

# Skill Title

Brief intro.

## When to Use
Trigger conditions.

## Quick Reference
Common commands/API calls.

## Procedure
Step-by-step instructions.

## Pitfalls
Known failure modes.

## Verification
How to confirm it worked.
```

**Required frontmatter fields:** `name`, `description`

### Skills Index (System Prompt)

`build_skills_system_prompt()` in `prompt_builder.py` (line 654) builds a compact
index injected into every system prompt:

```
## Skills (mandatory)
Before replying, scan the skills below. If a skill matches or is even
partially relevant to your task, you MUST load it with skill_view(name)
and follow its instructions...

<available_skills>
  mlops:
    - axolotl: YAML LLM fine-tuning (LoRA, DPO, GRPO)
  devops:
    - docker: Container management and Dockerfile creation
</available_skills>
```

**Two-layer cache:**
1. In-process LRU dict (keyed by skills_dir + tools + toolsets + platform + disabled list)
2. Disk snapshot (`.skills_prompt_snapshot.json`) validated by mtime/size manifest

**Conditional visibility:** Skills can declare `requires_tools`, `requires_toolsets`,
`fallback_for_tools`, `fallback_for_toolsets` to show/hide based on which tools
are available in the current session.

### skill_view Tool

- **Name:** `skill_view`
- **Toolset:** `skills`
- **Parameters:**
  - `name` (required): Skill name, category path, or `plugin:skill` qualified name
  - `file_path` (optional): Relative path to linked file (e.g. `references/api.md`)

**Lookup order (first match wins):**
1. Direct path: `skills_dir/name/SKILL.md`
2. Flat file: `skills_dir/name.md`
3. Recursive scan: any `SKILL.md` whose parent dir matches `name`

**Returns JSON with:**
- `content`: Full SKILL.md (preprocessed with template vars)
- `linked_files`: Dict mapping `references/`, `templates/`, `scripts/`, `assets/` to file lists
- `readiness_status`: `"available"` | `"setup_needed"` | `"unsupported"`
- `missing_required_environment_variables`: List of unset vars
- Telemetry: bumps `view_count` in `.usage.json`

**Preprocessing:** Substitutes `${HERMES_SKILL_DIR}`, `${HERMES_SESSION_ID}`, and
optionally executes inline-shell snippets (`` !`command` ``).

**Security:** Path traversal prevention, symlink escape blocking, prompt injection
detection (logged but not blocked), trust zone validation.

---

## 3. skill_manage Tool

### Tool Schema

- **Name:** `skill_manage`
- **Toolset:** `skills`
- **Parameters:**
  - `action` (required): `"create"` | `"patch"` | `"edit"` | `"delete"` | `"write_file"` | `"remove_file"`
  - `name` (required): Skill name (lowercase, hyphens/underscores/dots, max 64 chars)
  - `content`: Full SKILL.md (required for create/edit)
  - `category`: Optional category subdirectory
  - `old_string` / `new_string`: Find-and-replace for patch action
  - `replace_all`: Replace all occurrences (default: false)
  - `file_path` / `file_content`: For write_file/remove_file actions

### Actions

| Action | What it does | Key constraints |
|--------|-------------|-----------------|
| `create` | New skill directory + SKILL.md | Name collision check across all dirs |
| `edit` | Full SKILL.md rewrite | Validates frontmatter; rolls back on security scan failure |
| `patch` | Targeted find-and-replace | Fuzzy matching; defaults to SKILL.md; use `file_path` for other files |
| `delete` | Remove skill directory | Cleans up empty category dirs |
| `write_file` | Add/overwrite supporting files | Allowed dirs: `references/`, `templates/`, `scripts/`, `assets/`. Max 1 MiB |
| `remove_file` | Remove supporting files | Lists available files on not-found |

### Validation

- Name: `^[a-z0-9][a-z0-9._-]*$`, max 64 chars
- Frontmatter: Must parse as YAML, `name` and `description` required
- Description: max 1024 chars
- Content: max 100,000 chars
- **Pinned skill guard:** Refuses all writes to skills pinned via curator
- **Security scan** (optional, `skills.guard_agent_created` config): Checks for
  data exfiltration, prompt injection, destructive commands

### Output

JSON with `success`, `message`, `path`, `error`, `hint`, etc. On patch failure,
includes `file_preview` (first 500 chars).

### Implementation

- **File:** `tools/skill_manager_tool.py`
- **Fuzzy matcher:** `tools/fuzzy_match.py` — handles whitespace, indentation, escapes
- **Security:** `tools/skills_guard.py`, `tools/path_security.py`
- **Telemetry:** `tools/skill_usage.py` — tracks `patch_count`, `last_patched_at`

---

## 4. Autonomous Skill Creation — How It Actually Works

This is the most interesting part. The "autonomous skill creation after complex
tasks" is a **two-tier hybrid system**: foreground prompt guidance + background
review agent.

### Tier 1: Foreground Prompt Guidance (Advisory)

Two pieces of system prompt text nudge the LLM to suggest skill creation during
the conversation:

**`SKILLS_GUIDANCE`** (`prompt_builder.py:176`):
> After completing a complex task (5+ tool calls), fixing a tricky error,
> or discovering a non-trivial workflow, save the approach as a skill with
> skill_manage so you can reuse it next time.

**`build_skills_system_prompt()`** (`prompt_builder.py:867`):
> After difficult/iterative tasks, offer to save as a skill.

These are **purely advisory**. The LLM decides whether to act on them. There is
no code that enforces the "5+ tool calls" heuristic in the foreground.

### Tier 2: Background Review Agent (Automatic)

After the main conversation turn completes, the system can **automatically spawn
a background review agent** that autonomously creates/patches skills.

#### Trigger Mechanism

Two independent counters, checked at different granularities:

| Counter | Granularity | Threshold | Config key |
|---------|------------|-----------|------------|
| `_turns_since_memory` | Per user message (turn) | 10 turns | `memory.nudge_interval` |
| `_iters_since_skill` | Per tool-calling iteration | 10 iterations | `skills.creation_nudge_interval` |

**Key distinction:** A "turn" = one user message. An "iteration" = one round of
the agent loop where the LLM made tool calls. A single turn with heavy tool use
can rack up many iterations.

**Counter logic** (`run_agent.py`):

```
# Per-iteration (inside agent loop, line 10483):
if skill_manage in valid_tools:
    _iters_since_skill += 1

# Per-turn (at start of run_conversation, line 10203):
_turns_since_memory += 1

# Post-turn check (line 13462):
if _iters_since_skill >= 10 and skill_manage available:
    _should_review_skills = True
    _iters_since_skill = 0  # reset

# Spawn (line 13479):
if final_response and not interrupted and (review_memory or review_skills):
    _spawn_background_review(messages, review_memory, review_skills)
```

**Resets:** Counter resets to 0 when:
- Threshold is reached and review is triggered
- `skill_manage` is used directly in the foreground (lines 9184, 9534)

#### Background Review Agent

`_spawn_background_review()` (`run_agent.py:3451`) creates a **full AIAgent fork**
in a daemon thread:

**Configuration:**
- Same model, credentials, and provider as parent
- `max_iterations=8` (capped — can't run forever)
- Only `["memory", "skills"]` toolsets enabled
- `_skill_nudge_interval = 0` (prevents recursive review spawning)
- Inherits the full conversation history as context
- Stdout/stderr redirected to `/dev/null`
- Dangerous commands auto-denied (no shell access)

**The review prompt** is injected as the next "user" message. Three variants:

1. **`_SKILL_REVIEW_PROMPT`** — skills only (line 3256)
2. **`_MEMORY_REVIEW_PROMPT`** — memory only (line 3237)
3. **`_COMBINED_REVIEW_PROMPT`** — both (line 3332)

#### Skill Review Prompt (Full Text)

The skill review prompt (`run_agent.py:3256-3330`) instructs the background agent:

**Mindset:**
> Be ACTIVE -- most sessions produce at least one skill update, even if small.
> A pass that does nothing is a missed learning opportunity, not a neutral outcome.

**Target library shape:**
> CLASS-LEVEL skills, each with a rich SKILL.md and a references/ directory
> for session-specific detail. Not a long flat list of narrow one-session-one-skill
> entries.

**Signals to act on (any one is enough):**
1. User corrected style, tone, format, verbosity ("stop doing X", "this is too verbose")
2. User corrected workflow, approach, or sequence of steps
3. Non-trivial technique, fix, workaround, or debugging path emerged
4. A loaded skill turned out wrong, missing, or outdated

**Preference order (earliest that fits):**
1. **UPDATE A CURRENTLY-LOADED SKILL** — patch the skill that was in play
2. **UPDATE AN EXISTING UMBRELLA** — find a class-level skill via `skills_list` + `skill_view`
3. **ADD A SUPPORT FILE** under an existing umbrella:
   - `references/<topic>.md` — session detail, knowledge banks, API docs excerpts
   - `templates/<name>.<ext>` — starter files to copy/modify
   - `scripts/<name>.<ext>` — re-runnable actions (verification, fixture generators)
4. **CREATE A NEW CLASS-LEVEL UMBRELLA** — only when nothing exists.
   Name must be class-level, NOT session-specific ("fix-X", "debug-Y", PR number)

**User-preference embedding:**
> When the user complained about how you handled a task, the update belongs in
> the SKILL.md body, not just in memory. Memory = who the user is. Skills = how
> to do this class of task for this user.

#### What the User Sees

After the background review completes, successful actions are summarized:
```
  💾 Skill 'docker-compose' created. · Memory updated
```

This is printed via `_safe_print()` and optionally sent via `background_review_callback`
(used by gateway platforms like Telegram/Discord to notify the user).

### Complete Flow Diagram

```
User sends message
    |
    v
run_conversation() starts
    |
    +-- _turns_since_memory += 1  (if memory tool available)
    |
    v
Agent loop (tool-calling iterations)
    |
    +-- Each iteration: _iters_since_skill += 1
    |   (resets if agent calls skill_manage itself)
    |
    v
Agent produces final response -> delivered to user
    |
    v
Post-turn checks:
    |
    +-- _iters_since_skill >= 10?  --> _should_review_skills = True
    +-- _turns_since_memory >= 10? --> _should_review_memory = True
    |
    v
If either trigger fired AND response was not interrupted:
    |
    v
_spawn_background_review()
    |
    +-- Daemon thread
    +-- Full AIAgent fork (same model, max_iterations=8)
    +-- Only memory + skills toolsets
    +-- Conversation history injected as context
    +-- Review prompt appended as next user message
    |
    v
Background agent autonomously calls:
    - memory(action="add/replace", ...)
    - skill_manage(action="create/patch/edit/write_file", ...)
    |
    v
User sees: "💾 Skill 'X' created. · Memory updated"
```

---

## 5. Key Design Decisions

### Memory vs Skills — Division of Labor

| Dimension | Memory | Skills |
|-----------|--------|--------|
| **Content type** | Declarative facts | Procedural knowledge |
| **Example** | "User prefers concise responses" | Step-by-step Docker workflow |
| **Format** | Short entries separated by § | Full markdown with frontmatter |
| **Size** | ~800 tokens max | Up to 100K chars + supporting files |
| **Scope** | Global (applies to all tasks) | Task-class-specific |
| **Review trigger** | Every 10 turns | Every 10 tool-calling iterations |

### Frozen Snapshot Pattern

Memory injected into system prompt is frozen at session start. This is deliberate:
mid-session writes updating the system prompt would break LLM prefix cache
(every turn would need full re-processing). Tool responses always show live state.

### Skills Guard vs Pinned Skills

Two independent protection mechanisms:
- **Skills guard** (`skills.guard_agent_created`): Scans agent-created content for
  dangerous patterns (exfil, injection, destructive commands). Off by default.
- **Pinned skills** (curator feature): Completely blocks all writes. Used for
  curated/audited skills that shouldn't be modified by the agent.

### Background Review — Design Constraints

- Daemon thread (doesn't block the main conversation)
- 8 iteration cap (can't run forever)
- No recursive spawning (`_skill_nudge_interval = 0`)
- Auto-denies dangerous commands (no shell access)
- Best-effort (failures are logged, not surfaced as errors)
- Shares the same `MemoryStore` instance (writes are immediately visible to main agent)

---

## 6. Configuration Reference

```yaml
# config.yaml
memory:
  memory_enabled: true          # Enable MEMORY.md
  user_profile_enabled: true    # Enable USER.md
  nudge_interval: 10            # Turns between background memory reviews
  memory_char_limit: 2200       # Max chars in MEMORY.md
  user_char_limit: 1375         # Max chars in USER.md
  provider: ""                  # External memory provider plugin name

skills:
  creation_nudge_interval: 10   # Tool iterations between background skill reviews
  guard_agent_created: false    # Security scan agent-created skills
  disabled: []                  # List of skill names to hide
  template_vars: true           # Enable ${VAR} substitution in skills
  inline_shell: false           # Enable !`command` execution in skills
  inline_shell_timeout: 10      # Max seconds per inline-shell snippet
  external_dirs: []             # Additional read-only skill directories
```

---

## 7. File Reference

| File | Role |
|------|------|
| `agent/prompt_builder.py` | System prompt assembly — MEMORY_GUIDANCE, SKILLS_GUIDANCE, build_skills_system_prompt() |
| `tools/memory_tool.py` | Memory tool + MemoryStore class |
| `tools/skills_tool.py` | skill_view tool (849 lines of logic) |
| `tools/skill_manager_tool.py` | skill_manage tool (6 actions) |
| `tools/skill_usage.py` | Telemetry sidecar (.usage.json) |
| `tools/skills_guard.py` | Security scanning for agent-created skills |
| `tools/fuzzy_match.py` | Intelligent patch matching engine |
| `tools/path_security.py` | Traversal/escape prevention |
| `agent/skill_utils.py` | Skill discovery, frontmatter parsing, platform matching |
| `agent/skill_preprocessing.py` | Template var substitution, inline-shell expansion |
| `agent/skill_commands.py` | Slash command invocation (/skill-name) |
| `agent/memory_manager.py` | Orchestrates built-in + external memory providers |
| `agent/memory_provider.py` | Abstract base for memory provider plugins |
| `run_agent.py:1646-1762` | Agent init: memory store, skill nudge interval |
| `run_agent.py:3237-3581` | Background review: prompts, spawn logic, summarization |
| `run_agent.py:10195-10483` | Counter tracking (turns for memory, iterations for skills) |
| `run_agent.py:13462-13488` | Post-turn trigger check and review dispatch |
