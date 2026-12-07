# Instructions for Claude Code & AI Coding Agents

Follow `AGENTS.md` strictly:
1. Read `AI_HANDOFF.md` and `CHANGELOG.md` first before scanning source files.
2. Pick ONE atomic task from `AI_HANDOFF.md` Section 5 per session so you never run out of context mid-task.
3. **Always record progress before finishing or if tokens run low:**
   - Record every addition, improvement, bugfix, and test verification in `CHANGELOG.md`.
   - Update latest status, version, completed/remaining tasks, and project goal (if changed) in `AI_HANDOFF.md` and `README.md`.
4. Verify with `.\.venv\Scripts\python.exe -m pytest -v` (never mock SOLIDWORKS COM or fake `.SLDPRT` files).
5. Include version/changelog summary on every Git commit & push.
