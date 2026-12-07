# Linux quiz: suggestions on a question

Status: approved 2026-12-07.

## Intent

Let a learner send a suggestion or feedback about the question they are looking at. The quiz runs on Render
with its database on Neon.

## What the learner sees

At the bottom of every question page, in Study and Incident Mode:

    Suggestions or feedback on this question? Submit here

Clicking it opens the form in place:

    Feedback or suggestion for this scenario: <question title>
    [ text box ]
    What is 4 + 7? [    ]
    [ Submit ]

After sending, the form is replaced by a short thank-you. A wrong sum or an empty box shows a message, keeps the
typed text and gives a new sum. The learner never leaves the question, so an incident timer keeps showing.

## Goals

- Feedback is saved against the question it was written on.
- Generic bots can't fill the table.

## Non-goals

- No page in the app for reading feedback, and no email or other notification. The owner reads it in Neon.
- No replies, no accounts, no editing.
- No protection against someone targeting this site on purpose.

## Approaches

| Approach | Trade-off |
|---|---|
| **A table in the app's own database (picked)** | No new service or key; read with the Neon console |
| GitHub Issues | Alerts and a work list, but needs a token stored on Render |
| Google Forms | Easy to read, but sends data to Google and doesn't match the page |

Captcha: **a simple sum (picked)**, with a hidden trap field and a rate limit. Cloudflare Turnstile is stronger
but needs keys and a looser Content-Security-Policy.

## How it works

- New table `suggestions`: id, question id, mode, message (up to 1000 characters), created time. No visitor id
  and no IP address are stored.
- New migration. On Render it runs on start when `RUN_PREPARE=1`; on Kubernetes the initContainer runs it.
- New POST route under the question's URL, with the existing CSRF protection.
- Sum: made on the server for each page view. The session cookie holds only a keyed hash of the answer (the
  cookie is readable by the visitor), and it is cleared once used.
- Trap field: if filled, show the thank-you and save nothing.
- Rate limit: 5 per hour per visitor, using the existing limiter.
- Works without JavaScript, and returns to the same attempt.
- The message is plain text and is never rendered as HTML.

## Reading it

In the Neon SQL editor:

    SELECT s.created_at, q.slug, s.mode, s.message
    FROM suggestions s JOIN questions q ON q.id = s.question_id
    ORDER BY s.created_at DESC;

## Done when

- Unit tests cover: saved on a right answer; not saved on a wrong sum, filled trap, empty or too long message;
  rate limit.
- README and `docs/changelog/changelog.md` are updated.
