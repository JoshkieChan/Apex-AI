## What changed

<!-- One paragraph. Link the issue or audit finding this addresses. -->

## Evidence

- [ ] `uv run ruff check .` and `uv run ruff format --check .`
- [ ] `uv run mypy`
- [ ] `uv run pytest`
- [ ] Web: `npm test`, `npm run typecheck`, `npm run build` (if `web/` changed)
- [ ] Docs/status updated for any behavior change; claims match running behavior
- [ ] No secrets, tokens, or `.env` contents in the diff

## Friction / known limits

<!-- List remaining friction above any verdict. Do not bury it under a score. -->
