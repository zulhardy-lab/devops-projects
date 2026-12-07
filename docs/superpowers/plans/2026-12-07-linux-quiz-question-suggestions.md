# Linux quiz question suggestions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** A learner can send feedback about the question on screen, protected by a simple sum.

**Architecture:** One new table, one POST route in the `play` blueprint, one template partial, one small script.

**Tech Stack:** Flask, SQLAlchemy, Alembic, Flask-Limiter, plain JavaScript. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-07-linux-quiz-question-suggestions-design.md`

## Global Constraints

- Message: 1 to 1000 characters. No visitor id or IP stored. Never rendered as HTML.
- Limit: 5 saved per hour per visitor (plus 30 posts per hour, so failed sums are bounded too).
- No inline script or style (Content-Security-Policy).

## Review Focus

- A multi-line message near 1000 characters (browsers send CRLF) is accepted.
- A NUL character does not crash PostgreSQL.
- A second question open in another tab does not invalidate the first tab's sum.
- An incident's time-out reload does not lose typed text.
- Replaying or omitting the sum cookie is rejected.

### Task 1: Table

**Files:** `models/suggestion.py`, `models/__init__.py`, `migrations/versions/0002_suggestions.py`
**Produces:** `Suggestion(id, question_id, mode, message, created_at)`

- [ ] Add model and migration; `pytest tests/test_migrations.py` passes.

### Task 2: Sum, route and form

**Files:** `services/captcha.py`, `blueprints/play/routes.py`, `templates/play/_suggest.html`,
`templates/play/question.html`, `static/js/suggest.js`, `static/css/theme.css`, `tests/test_suggestions.py`

**Produces:** `new_sum(slug) -> str`, `check_sum(slug, answer) -> bool`;
`POST /play/<slug>/suggestion` with `attempt_id`, `message`, `sum`, `website` (trap).
JSON: 200 `{sent: true}`, or 422 `{error, sum_question}`. Without JavaScript: 303 on success, the page with the
text kept (422) on error.

- [ ] Write `tests/test_suggestions.py`; watch it fail.
- [ ] Implement; the whole test folder passes.

### Task 3: Docs and browser check

**Files:** `apps/linux-quiz/README.md`, `docs/changelog/changelog.md`

- [ ] Document the feature and the reading query.
- [ ] Run the app, send a suggestion in the browser, check the row.
