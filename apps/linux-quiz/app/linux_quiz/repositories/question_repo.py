from linux_quiz.extensions import db
from linux_quiz.models import CommandAlias, Question
from linux_quiz.services.answer_matcher import Alias, AnswerSpec


def get_active_by_slug(slug: str) -> Question | None:
    return db.session.query(Question).filter_by(slug=slug, is_active=True).one_or_none()


def answer_specs(question: Question) -> list[AnswerSpec]:
    return [AnswerSpec(id=a.id, kind=a.kind, value=a.value, display=a.display) for a in question.answers]


def aliases() -> list[Alias]:
    rows = db.session.query(CommandAlias).order_by(CommandAlias.sort_order)
    return [Alias(pattern=r.pattern, replacement=r.replacement) for r in rows]


def active_count_in_category(category_id: int) -> int:
    return db.session.query(Question).filter_by(category_id=category_id, is_active=True).count()
