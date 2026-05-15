---
allowed-tools: Bash(git diff:*), Bash(git log:*), Bash(git status:*), Read
description: Generate PR description from current branch changes
---

## Changed files
Run: git diff --name-only main...HEAD 2>/dev/null || git diff --name-only HEAD~5

## Commit history
Run: git log --oneline main...HEAD 2>/dev/null || git log --oneline -10

## Diff summary
Run: git diff main...HEAD 2>/dev/null | head -200

Generate a PR description with:
1. Summary (1-2 sentences)
2. What changed and why
3. How to test
4. Breaking changes (if any)
