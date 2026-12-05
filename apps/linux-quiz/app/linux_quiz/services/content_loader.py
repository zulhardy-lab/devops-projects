"""Question content: load and validate the YAML files under app/content, then sync them to the database
(spec §5.2, §8.2). Loading never touches the database, so `flask ltq prepare` fails on a broken file
before migrating anything."""
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

from linux_quiz.extensions import db
from linux_quiz.models import AcceptedAnswer, Category, CommandAlias, Question
from linux_quiz.models._types import DIFFICULTIES, SEVERITIES, utcnow
from linux_quiz.services.answer_matcher import Alias, AnswerSpec, AnswerTooLong, normalize

DEFAULT_TIME_LIMIT_S = {"beginner": 600, "intermediate": 900, "advanced": 1200}
MAX_ENVIRONMENT_KEYS = 6

# Spec §13: questions per category and difficulty.
TARGET_BREAKDOWN: dict[str, dict[str, int]] = {
    "logs": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "services": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "processes": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "cpu": {"beginner": 3, "intermediate": 3, "advanced": 1},
    "memory": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "disk": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "networking": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "permissions": {"beginner": 4, "intermediate": 4, "advanced": 2},
    "packages": {"beginner": 3, "intermediate": 3, "advanced": 1},
    "docker": {"beginner": 3, "intermediate": 3, "advanced": 2},
    "kubernetes": {"beginner": 3, "intermediate": 3, "advanced": 2},
}

_REQUIRED = ("slug", "title", "category", "difficulty", "severity", "environment", "incident", "prompt",
             "accepted", "hints", "explanation", "follow_up")
_OPTIONAL = ("time_limit",)

# Incident and explanation text is Markdown written by us; raw HTML in it is still escaped, not rendered.
_markdown = MarkdownIt("commonmark", {"html": False})


class ContentError(Exception):
    pass


@dataclass(frozen=True)
class CategorySpec:
    slug: str
    name: str
    description: str


@dataclass(frozen=True)
class AliasSpec:
    pattern: str
    replacement: str
    note: str

    def to_alias(self) -> Alias:
        return Alias(pattern=self.pattern, replacement=self.replacement)


@dataclass(frozen=True)
class AnswerEntry:
    kind: str  # "exact" | "regex"
    value: str
    display: str


@dataclass(frozen=True)
class QuestionSpec:
    slug: str
    title: str
    category: str
    difficulty: str
    severity: str
    environment: dict
    time_limit: int
    incident: str
    prompt: str
    accepted: tuple[AnswerEntry, ...]
    hints: tuple[str, str, str]
    explanation: str
    follow_up: tuple[str, ...]

    def answer_specs(self) -> list[AnswerSpec]:
        return [AnswerSpec(id=None, kind=a.kind, value=a.value, display=a.display) for a in self.accepted]

    def content_hash(self) -> str:
        canonical = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ContentSet:
    categories: tuple[CategorySpec, ...]
    questions: tuple[QuestionSpec, ...]
    aliases: tuple[AliasSpec, ...]


@dataclass(frozen=True)
class SyncReport:
    created: int
    updated: int
    deactivated: int


# ---- loading -------------------------------------------------------------------------------------------

def _read_yaml(path: Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ContentError(f"{path}: cannot read: {exc}") from exc


def _text(path: Path, data: dict, field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ContentError(f"{path}: {field}: must be a non-empty string")
    return value.strip()


def _environment(path: Path, value) -> dict:
    if not isinstance(value, dict):
        raise ContentError(f"{path}: environment: must be a mapping")
    if len(value) > MAX_ENVIRONMENT_KEYS:
        raise ContentError(f"{path}: environment: at most {MAX_ENVIRONMENT_KEYS} entries, got {len(value)}")
    return {str(k): str(v) for k, v in value.items()}


def _accepted(path: Path, value) -> tuple[AnswerEntry, ...]:
    if not isinstance(value, list) or not value:
        raise ContentError(f"{path}: accepted: needs at least one answer")
    entries = []
    for i, item in enumerate(value):
        where = f"{path}: accepted[{i}]"
        if not isinstance(item, dict):
            raise ContentError(f"{where}: must be a mapping")
        if set(item) == {"exact"} and isinstance(item["exact"], str) and item["exact"].strip():
            exact = item["exact"].strip()
            entries.append(AnswerEntry(kind="exact", value=exact, display=exact))
            continue
        if set(item) == {"regex", "display"}:
            pattern, display = item["regex"], item["display"]
            if not (isinstance(pattern, str) and isinstance(display, str) and display.strip()):
                raise ContentError(f"{where}: regex and display must be strings")
            try:
                compiled = re.compile(pattern)
            except re.error as exc:
                raise ContentError(f"{where}: regex does not compile: {exc}") from exc
            try:
                normalized_display = normalize(display)
            except AnswerTooLong as exc:
                raise ContentError(f"{where}: display is too long") from exc
            if not compiled.fullmatch(normalized_display):
                raise ContentError(f"{where}: display {display!r} does not match its own regex")
            entries.append(AnswerEntry(kind="regex", value=pattern, display=display.strip()))
            continue
        raise ContentError(f"{where}: must be {{exact: ...}} or {{regex: ..., display: ...}}")
    return tuple(entries)


def load_question_file(path: Path) -> QuestionSpec:
    data = _read_yaml(path)
    if not isinstance(data, dict):
        raise ContentError(f"{path}: must be a mapping of fields")
    for field in _REQUIRED:
        if field not in data:
            raise ContentError(f"{path}: {field}: missing")
    unknown = sorted(set(data) - set(_REQUIRED) - set(_OPTIONAL))
    if unknown:
        raise ContentError(f"{path}: {', '.join(unknown)}: unknown field")

    slug = _text(path, data, "slug")
    if slug != path.stem:
        raise ContentError(f"{path}: slug: {slug!r} does not match the file name")
    difficulty = data["difficulty"]
    if difficulty not in DIFFICULTIES:
        raise ContentError(f"{path}: difficulty: must be one of {', '.join(DIFFICULTIES)}")
    severity = data["severity"]
    if severity not in SEVERITIES:
        raise ContentError(f"{path}: severity: must be one of {', '.join(SEVERITIES)}")
    hints = data["hints"]
    if not (isinstance(hints, list) and len(hints) == 3
            and all(isinstance(h, str) and h.strip() for h in hints)):
        raise ContentError(f"{path}: hints: needs exactly 3 non-empty hints")
    follow_up = data["follow_up"]
    if not (isinstance(follow_up, list) and all(isinstance(f, str) and f.strip() for f in follow_up)):
        raise ContentError(f"{path}: follow_up: must be a list of strings")
    time_limit = data.get("time_limit", DEFAULT_TIME_LIMIT_S[difficulty])
    if not isinstance(time_limit, int) or isinstance(time_limit, bool) or not 60 <= time_limit <= 3600:
        raise ContentError(f"{path}: time_limit: must be whole seconds between 60 and 3600")

    return QuestionSpec(
        slug=slug,
        title=_text(path, data, "title"),
        category=_text(path, data, "category"),
        difficulty=difficulty,
        severity=severity,
        environment=_environment(path, data["environment"]),
        time_limit=time_limit,
        incident=_text(path, data, "incident"),
        prompt=_text(path, data, "prompt"),
        accepted=_accepted(path, data["accepted"]),
        hints=tuple(h.strip() for h in hints),
        explanation=_text(path, data, "explanation"),
        follow_up=tuple(f.strip() for f in follow_up),
    )


def _load_categories(path: Path) -> tuple[CategorySpec, ...]:
    data = _read_yaml(path)
    if not isinstance(data, list) or not data:
        raise ContentError(f"{path}: must be a non-empty list")
    categories = []
    for i, item in enumerate(data):
        if not (isinstance(item, dict) and set(item) == {"slug", "name", "description"}
                and all(isinstance(v, str) for v in item.values())):
            raise ContentError(f"{path}: [{i}]: needs exactly slug, name and description strings")
        categories.append(CategorySpec(**item))
    slugs = [c.slug for c in categories]
    if len(set(slugs)) != len(slugs):
        raise ContentError(f"{path}: duplicate category slug")
    return tuple(categories)


def _load_aliases(path: Path) -> tuple[AliasSpec, ...]:
    data = _read_yaml(path)
    if data is None:
        return ()
    if not isinstance(data, list):
        raise ContentError(f"{path}: must be a list")
    aliases = []
    for i, item in enumerate(data):
        if not (isinstance(item, dict) and set(item) == {"pattern", "replacement", "note"}
                and all(isinstance(v, str) for v in item.values())):
            raise ContentError(f"{path}: [{i}]: needs exactly pattern, replacement and note strings")
        try:
            re.compile(item["pattern"])
        except re.error as exc:
            raise ContentError(f"{path}: [{i}]: pattern does not compile: {exc}") from exc
        aliases.append(AliasSpec(**item))
    return tuple(aliases)


def load_all(root: Path) -> ContentSet:
    root = Path(root)
    categories = _load_categories(root / "categories.yaml")
    aliases = _load_aliases(root / "aliases.yaml")
    known = {c.slug for c in categories}
    questions: list[QuestionSpec] = []
    seen: dict[str, Path] = {}
    for path in sorted((root / "questions").glob("*/*.yaml")):
        spec = load_question_file(path)
        if spec.category not in known:
            raise ContentError(f"{path}: category: {spec.category!r} is not in categories.yaml")
        if spec.category != path.parent.name:
            raise ContentError(f"{path}: category: {spec.category!r} does not match its folder")
        if spec.slug in seen:
            raise ContentError(f"{path}: slug: duplicate of {seen[spec.slug]}")
        seen[spec.slug] = path
        questions.append(spec)
    return ContentSet(categories=categories, questions=tuple(questions), aliases=aliases)


# ---- syncing -------------------------------------------------------------------------------------------

def _sync_categories(categories: tuple[CategorySpec, ...]) -> dict[str, Category]:
    existing = {c.slug: c for c in db.session.query(Category)}
    for order, spec in enumerate(categories):
        row = existing.get(spec.slug)
        if row is None:
            row = Category(slug=spec.slug)
            db.session.add(row)
            existing[spec.slug] = row
        row.name, row.description, row.sort_order = spec.name, spec.description, order
    db.session.flush()
    return existing


def _sync_aliases(aliases: tuple[AliasSpec, ...]) -> None:
    current = [(a.pattern, a.replacement, a.note)
               for a in db.session.query(CommandAlias).order_by(CommandAlias.sort_order)]
    wanted = [(a.pattern, a.replacement, a.note) for a in aliases]
    if current == wanted:
        return
    db.session.query(CommandAlias).delete()
    for order, (pattern, replacement, note) in enumerate(wanted):
        db.session.add(CommandAlias(pattern=pattern, replacement=replacement, note=note, sort_order=order))


def _apply(row: Question, spec: QuestionSpec, category: Category, digest: str) -> None:
    row.title = spec.title
    row.incident_md = _markdown.render(spec.incident)
    row.prompt = spec.prompt
    row.category = category
    row.difficulty = spec.difficulty
    row.hint_1, row.hint_2, row.hint_3 = spec.hints
    row.explanation_md = _markdown.render(spec.explanation)
    row.follow_up = list(spec.follow_up)
    row.severity = spec.severity
    row.environment = dict(spec.environment)
    row.incident_time_limit_s = spec.time_limit
    row.content_hash = digest
    row.is_active = True
    row.updated_at = utcnow()
    # Keep the row of every answer that is still accepted, so its id (which submissions point at) survives
    # an edit; removed answers are deleted and their submissions unlinked (ON DELETE SET NULL).
    kept = {(a.kind, a.value): a for a in row.answers}
    answers = []
    for i, entry in enumerate(spec.accepted):
        answer = kept.pop((entry.kind, entry.value), None) or AcceptedAnswer(kind=entry.kind, value=entry.value)
        answer.display, answer.sort_order = entry.display, i
        answers.append(answer)
    row.answers = answers


def sync(content: ContentSet) -> SyncReport:
    """Upsert questions by slug; skip unchanged ones; deactivate (never delete) questions no longer in the
    content, since attempts reference them. Commits."""
    categories = _sync_categories(content.categories)
    _sync_aliases(content.aliases)
    existing = {q.slug: q for q in db.session.query(Question)}
    created = updated = deactivated = 0
    for spec in content.questions:
        digest = spec.content_hash()
        row = existing.get(spec.slug)
        if row is None:
            row = Question(slug=spec.slug, created_at=utcnow())
            db.session.add(row)
            created += 1
        elif row.content_hash == digest and row.is_active:
            continue
        else:
            updated += 1
        _apply(row, spec, categories[spec.category], digest)
    in_content = {spec.slug for spec in content.questions}
    for slug, row in existing.items():
        if slug not in in_content and row.is_active:
            row.is_active = False
            row.updated_at = utcnow()
            deactivated += 1
    db.session.commit()
    return SyncReport(created=created, updated=updated, deactivated=deactivated)
