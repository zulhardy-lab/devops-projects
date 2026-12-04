"""What the question page shows for one attempt. Everything comes from server state: hints only once used,
answers and the explanation only once the attempt is finished."""
from datetime import timezone

from linux_quiz.models import Attempt, Question
from linux_quiz.models._types import utcnow
from linux_quiz.repositories import progress_repo, question_repo
from linux_quiz.services import scoring

RESULT_TITLES = {
    "solved": "Solved",
    "revealed": "Answer shown",
    "skipped": "Skipped",
    "failed": "Marked as failed",
    "timed_out": "Time's up",
    "abandoned": "Abandoned",
}
DIFFICULTY_TONES = {"beginner": "green", "intermediate": "amber", "advanced": "red"}
HINT_LABELS = ("No hints", "1 hint", "2 hints", "3 hints")


def mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _utc(moment):
    return moment if moment is None or moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def attempt_view(question: Question, attempt: Attempt) -> dict:
    is_open = attempt.status == "open"
    d, mode = question.difficulty, attempt.mode
    last = progress_repo.last_submission(attempt.id) if is_open else None
    next_hint = attempt.hints_used + 1
    ladder = [(label, scoring.attempt_points("solved", i, d, mode), is_open and i == attempt.hints_used)
              for i, label in enumerate(HINT_LABELS)]
    if mode == "study":
        ladder.append(("Show answer", scoring.REVEAL_POINTS, False))
    displays = list(dict.fromkeys(a.display for a in question.answers))
    deadline, started, finished = _utc(attempt.deadline_at), _utc(attempt.started_at), _utc(attempt.finished_at)
    return {
        "now_iso": utcnow().isoformat(),
        "deadline_iso": deadline.isoformat() if deadline else "",
        "time_left": mmss((deadline - utcnow()).total_seconds()) if deadline and is_open else "00:00",
        "time_limit": mmss(question.incident_time_limit_s),
        "time_used": mmss((finished - started).total_seconds()) if finished and started else "",
        "incident_payout": scoring.max_points(d, "incident"),
        "question_difficulty_mult": scoring.DIFFICULTY_MULT[d],
        "incident_ref": f"INC-{attempt.id:04d}",
        "question": question,
        "attempt": attempt,
        "mode": mode,
        "is_open": is_open,
        "host": question.environment.get("host", "host"),
        "difficulty_tone": DIFFICULTY_TONES[d],
        "hints_shown": question.hints()[:attempt.hints_used],
        "hints_left": attempt.hints_used < 3,
        "hint_label": (f"Hint {next_hint} of 3 (max {scoring.attempt_points('solved', next_hint, d, mode)} XP)"
                       if next_hint <= 3 else "No hints left"),
        "last_wrong": last.normalized if last is not None and not last.is_correct else None,
        "result_title": RESULT_TITLES.get(attempt.status, ""),
        "also_accepted": displays,
        "ladder": ladder,
        "multipliers": f"{d.capitalize()} ×{scoring.DIFFICULTY_MULT[d]} · {mode.capitalize()} ×{scoring.MODE_MULT[mode]}",
        "category_solved": progress_repo.solved_in_category(attempt.user_id, question.category_id),
        "category_total": question_repo.active_count_in_category(question.category_id),
    }
