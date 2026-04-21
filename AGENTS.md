# Repository Guidelines

## Project Structure & Module Organization
`agents/` contains the Python reference implementations for `s01` through `s12` plus `s_full.py`. `tests/` holds lightweight Python checks for script compilation and selected runtime behavior. `docs/` stores session writeups in `en/`, `zh/`, and `ja/`. `skills/` contains reusable skill definitions. `web/` is the Next.js site for browsing the course content; its app code lives in `web/src`, static assets in `web/public`, and generated content in `web/src/data/generated`.

## Build, Test, and Development Commands
Install Python dependencies with `pip install -r requirements.txt`. Run the tutorial agents directly, for example `python agents/s01_agent_loop.py`, `python agents/s12_worktree_task_isolation.py`, or `python agents/s_full.py`. Run Python tests with `python -m pytest tests -q`. For the site, use `cd web && npm install`, then `npm run dev` for local preview and `npm run build` for production export. `cd web && npm run extract` regenerates the derived JSON content consumed by the site.

## Coding Style & Naming Conventions
Follow existing style instead of introducing new conventions. Python uses 4-space indentation, snake_case for functions/files, and session-prefixed filenames such as `s08_background_tasks.py`. TypeScript/React uses double quotes, typed imports where helpful, PascalCase component exports, and mostly kebab-case file names such as `message-flow.tsx`. Keep multilingual docs aligned by session name, for example `docs/zh/s04-subagent.md`. Avoid adding new dependencies or config tools unless the change requires them.

## Testing Guidelines
Python tests are the current enforcement layer. Add new tests under `tests/` with filenames starting with `test_`. Prefer small, isolated checks like the existing `pytest` compile smoke test and the `unittest` case for `s_full.py`. Run `python -m pytest tests -q` before opening a PR. If a change affects generated site data, rerun `npm run extract` in `web/` and verify `npm run build`.

## Commit & Pull Request Guidelines
Recent history favors short, imperative commit subjects with a scope when useful, such as `fix(web): ...`, `Fix ...`, or `refine: ...`. Keep commits focused on one concern. PRs should explain the affected session(s) or web area, summarize behavior changes, list validation steps, and link the related issue or PR when applicable. Include screenshots or short recordings for visible `web/` UI changes.

## Security & Configuration Tips
Start from `.env.example` and keep secrets out of Git. Python agents expect environment such as `MODEL_ID`; some flows also read Anthropic-compatible settings from the shell. Treat `web/src/data/generated/` as build output: regenerate it from source content instead of editing it manually unless the change is intentionally post-processed.

## Coding Agent Roadmap
The repository now also contains a product-oriented local coding agent under `coding_agent/`. Work on that subtree should follow `skills/coding-agent-roadmap/SKILL.md` as the authoritative implementation outline. Load that roadmap only when a task explicitly involves `coding_agent/`, the OpenAI-compatible provider layer, patch approval flow, or the coding-agent CLI. Do not inject it for unrelated tutorial, docs, or web tasks.
