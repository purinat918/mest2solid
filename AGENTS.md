# Mandatory Rules for Any AI Agent (Antigravity / Claude Code / Codex / Cursor)

Before reading codebase files or making edits:
1. **Read First (Low-Token Context):** Open `AI_HANDOFF.md` and `CHANGELOG.md` first — they hold the system goal, current status, verified SOLIDWORKS 2023 COM pitfalls, and the next atomic task queue.
2. **Work Incrementally (Prevent Token Loss):** Execute ONE atomic task from `AI_HANDOFF.md` Section 5 at a time.
3. **Checkpoint Early & Before Session End:** Whenever you finish a subtask — or if context/tokens are running low — IMMEDIATELY update:
   - `CHANGELOG.md` (what was Added, Changed, Fixed, and Verified in this version/commit)
   - `AI_HANDOFF.md` (Section 2 current version/status, Section 5 completed vs next tasks, and any newly discovered environment/API pitfalls)
   - `README.md` (update the module status table if a System/Phase changed, and keep the project goal accurate)
4. **Verify Real Behavior:** Run `.\.venv\Scripts\python.exe -m pytest -v` (or `-m "not solidworks"` during pure-Python edits). Never mock SOLIDWORKS COM or fake `.SLDPRT` files.
5. **Commit With Version Summary:** Every Git commit/push must match the updated `CHANGELOG.md` entry (`git tag vX.Y.Z` on version bumps).
