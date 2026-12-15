---
title: A rule is written once, in the rule file or in a skill that loads on demand
date: 2026-12-09
type: analysis
status: current
---

# 0009 A rule is written once, in the rule file or in a skill that loads on demand

This record replaces [0001](0001-one-rule-root.md). A global rule is written
once, in one of three files: `config/claude/CLAUDE.md`, or the skill
`review-merge` or `delegate`. The two skills hold the rules that apply only
when a session reviews, merges or delegates, and `CLAUDE.md` says when to load
each. `config/codex/AGENTS.md` is still built from all the rules, and the
build stops when a rule name is in two files.

Why: `CLAUDE.md` loads into every session of every project, and the two
groups were 115 of its 241 lines.

Rejected: a hook that puts the rules into the session when the first agent
starts or the first merge runs. It loads by code, but the rules are needed
before the call is written, when the session decides what to hand over.
