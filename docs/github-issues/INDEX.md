# Skill Memory / Review / Autolearning / Management System — GitHub Issues

Source: [nousresearch/hermes-agent](https://github.com/NousResearch/hermes-agent)
Scraped: 2026-04-29

## Summary

35 relevant open issues across 6 categories. The community's loudest pain points:

1. **Background review agent is fragile** — wrong model, missing credentials, stale writes, duplicate provider instances
2. **Skills accumulate without cleanup** — no lifecycle, no pruning, no conflict detection
3. **Auto-created skills are low quality** — bad names, one-off tasks persisted, no validation
4. **Memory operations break silently** — delete/replace fail, context compaction causes amnesia, nudge counters reset
5. **No user control over what the agent learns** — no approval gate, no audit trail, no revocation UI

---

## A. Background Review System Bugs (7 issues)

Core problem: `_spawn_background_review()` forks an AIAgent that inherits wrong config, creates duplicate resources, and can write stale data.

| # | Title | Priority | File |
|---|-------|----------|------|
| [#9055](https://github.com/NousResearch/hermes-agent/issues/9055) | Background review can write stale memory/skill updates without live-state guard | P2 | [9055.md](./9055.md) |
| [#8517](https://github.com/NousResearch/hermes-agent/issues/8517) | Background memory review uses cheap model from smart routing — cannot call tools | P2 | [8517.md](./8517.md) |
| [#8506](https://github.com/NousResearch/hermes-agent/issues/8506) | Memory nudge never triggers when smart model routing is enabled | P2 | [8506.md](./8506.md) |
| [#5129](https://github.com/NousResearch/hermes-agent/issues/5129) | Background memory review creates second provider instance on same DB | — | [5129.md](./5129.md) |
| [#15543](https://github.com/NousResearch/hermes-agent/issues/15543) | Background Review Agent Fails with Custom Providers (Missing api_key/base_url) | P2 | [15543.md](./15543.md) |
| [#15882](https://github.com/NousResearch/hermes-agent/issues/15882) | _spawn_background_review doesn't pass base_url / api_key — context length detection fails | P2 | [15882.md](./15882.md) |
| [#13075](https://github.com/NousResearch/hermes-agent/issues/13075) | Memory/Skill Review Issues in run_agent (counter reset, duplicate reviews) | — | [13075.md](./13075.md) |

---

## B. Curator / Skill Lifecycle Management (7 issues)

Core problem: Skills only accumulate, never decay. The Curator (PR #16049) is the first attempt at a retirement loop but has open design questions and a config regression.

| # | Title | Priority | File |
|---|-------|----------|------|
| [#7816](https://github.com/NousResearch/hermes-agent/issues/7816) | Skill lifecycle management — usage metadata, staleness, archival, and revalidation | P3 | [7816.md](./7816.md) |
| [#16077](https://github.com/NousResearch/hermes-agent/issues/16077) | RFC: review the Curator — background skill maintenance (PR #16049) | P3 | [16077.md](./16077.md) |
| [#17572](https://github.com/NousResearch/hermes-agent/issues/17572) | curator.auxiliary config is dead — curator always runs on main model | P2 | [17572.md](./17572.md) |
| [#11425](https://github.com/NousResearch/hermes-agent/issues/11425) | Skills lifecycle management — usage tracking, stale detection, and auto-cleanup | P3 | [11425.md](./11425.md) |
| [#12877](https://github.com/NousResearch/hermes-agent/issues/12877) | Serious systemic defects in skills system: no pruning, island isolation, missing conflict detection | P3 | [12877.md](./12877.md) |
| [#13534](https://github.com/NousResearch/hermes-agent/issues/13534) | Skill Management — Usage Tracking, Conflict Detection, and Pre-Creation Validation | — | [13534.md](./13534.md) |
| [#16852](https://github.com/NousResearch/hermes-agent/issues/16852) | Skills overlay architecture: separate bundled (upstream) from custom (user) layers | P3 | [16852.md](./16852.md) |

---

## C. Skill Creation Quality & Auto-Trigger (7 issues)

Core problem: Agent creates skills too eagerly (5 tool calls = skill), names them poorly, can't validate them, and LLMs ignore the "scan skills" instruction.

| # | Title | Priority | File |
|---|-------|----------|------|
| [#4538](https://github.com/NousResearch/hermes-agent/issues/4538) | Skill auto-named incorrectly — one-off tasks get persisted | — | [4538.md](./4538.md) |
| [#416](https://github.com/NousResearch/hermes-agent/issues/416) | Skill Validation & Linting — Automated Quality Checks on Create/Edit | — | [416.md](./416.md) |
| [#429](https://github.com/NousResearch/hermes-agent/issues/429) | Skill Lifecycle Quality — Better Descriptions, Proactive Improvement Loop | — | [429.md](./429.md) |
| [#4589](https://github.com/NousResearch/hermes-agent/issues/4589) | Skills never auto-trigger — LLM ignores skill_view() instruction | P3 | [4589.md](./4589.md) |
| [#12340](https://github.com/NousResearch/hermes-agent/issues/12340) | Make auto skill-save configurable — hardcoded review prompts break local LLMs | P3 | [12340.md](./12340.md) |
| [#1935](https://github.com/NousResearch/hermes-agent/issues/1935) | Skill Factory — meta-skill that auto-generates skills from live sessions | — | [1935.md](./1935.md) |
| [#3626](https://github.com/NousResearch/hermes-agent/issues/3626) | Track skill patch/edit history for auditability | — | [3626.md](./3626.md) |

---

## D. Memory System Bugs (5 issues)

| # | Title | Priority | File |
|---|-------|----------|------|
| [#17251](https://github.com/NousResearch/hermes-agent/issues/17251) | Context Compaction Demotes Memory to "Background Reference", Causing Memory Loss | P1 | [17251.md](./17251.md) |
| [#17177](https://github.com/NousResearch/hermes-agent/issues/17177) | Memory limits agent creativity (learned patterns override creative tasks) | P2 | [17177.md](./17177.md) |
| [#15843](https://github.com/NousResearch/hermes-agent/issues/15843) | Memory Tool Cannot Delete Old Data — remove/replace operations failing | P2 | [15843.md](./15843.md) |
| [#10694](https://github.com/NousResearch/hermes-agent/issues/10694) | Memory provider output sanitization — prompt-structuring tags pass through | P2 | [10694.md](./10694.md) |
| [#10771](https://github.com/NousResearch/hermes-agent/issues/10771) | Automatic Memory Consolidation (Auto Dream) — stale dates, contradictions, duplicates | P3 | [10771.md](./10771.md) |

---

## E. Self-Improvement Governance & User Control (5 issues)

Core problem: No authorization boundary for agent self-modification. No user approval gate, no tiered permissions, no revocation UI.

| # | Title | Priority | File |
|---|-------|----------|------|
| [#17583](https://github.com/NousResearch/hermes-agent/issues/17583) | Skills: user-locked vs self-improving tiers + user-feedback-driven updates | P3 | [17583.md](./17583.md) |
| [#8218](https://github.com/NousResearch/hermes-agent/issues/8218) | Define MVP self-modifying skill authorization contract | P3 | [8218.md](./8218.md) |
| [#1156](https://github.com/NousResearch/hermes-agent/issues/1156) | Review and revoke agent memory — user control over learned knowledge | — | [1156.md](./1156.md) |
| [#13578](https://github.com/NousResearch/hermes-agent/issues/13578) | Configurable model for background memory and skill reviews | — | [13578.md](./13578.md) |
| [#16761](https://github.com/NousResearch/hermes-agent/issues/16761) | Customizable Reflection Prompt for Background Review | P3 | [16761.md](./16761.md) |

---

## F. Security & Advanced Features (4 issues)

| # | Title | Priority | File |
|---|-------|----------|------|
| [#16461](https://github.com/NousResearch/hermes-agent/issues/16461) | Default skills.guard_agent_created to true | P3 | [16461.md](./16461.md) |
| [#13686](https://github.com/NousResearch/hermes-agent/issues/13686) | skills_guard false-positive regex blocks legitimate agent-created skills | — | [13686.md](./13686.md) |
| [#17497](https://github.com/NousResearch/hermes-agent/issues/17497) | Research disclosure: static review observations for skill artifacts | P3 | [17497.md](./17497.md) |
| [#17042](https://github.com/NousResearch/hermes-agent/issues/17042) | Executable reflexes and confidence scoring for skills | P3 | [17042.md](./17042.md) |

---

## Cross-Cutting Themes

1. **Review agent isolation is broken**: #9055, #8517, #5129, #15543, #15882 all trace to `_spawn_background_review()` not properly inheriting or isolating parent agent state.

2. **No feedback loop**: Skills are created but never validated, tracked, or improved. #7816, #11425, #13534, #12877, #429, #416 all request the same thing from different angles. The Curator (#16077) is the first response.

3. **Cost control for autolearning**: #13578, #17572, #12340 — background review on expensive models is wasteful; users need routing control.

4. **User sovereignty**: #17583, #8218, #1156, #16461 — agent learns autonomously but user has no approval gate, no audit trail, no revocation.

5. **Skill discovery is model-dependent**: #4589, #429 — smaller/cheaper LLMs ignore the "scan skills" instruction; need deterministic trigger matching.


---
Bowei comments:
curator being relatively new is interesting. we should double check that --  i thought i saw it in the code

user sovereignty is the main thing

model depedency is a real problem too, i want more fine grained control over skill triggering logic

cost control shows that there's also a desire for some degree of optim

