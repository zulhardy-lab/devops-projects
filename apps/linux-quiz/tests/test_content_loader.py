"""The content loader: validation of question files and the idempotent sync to the database."""
from pathlib import Path

import pytest
import yaml
from sqlalchemy import inspect

from linux_quiz import create_app
from linux_quiz.extensions import db
from linux_quiz.models import Attempt, CommandAlias, Question
from linux_quiz.services.content_loader import ContentError, SyncReport, load_all, sync
from helpers import make_user

CATEGORIES = [
    {"slug": "memory", "name": "Memory", "description": "RAM and swap."},
    {"slug": "disk", "name": "Disk", "description": "Filesystems."},
]
ALIASES = [{"pattern": r"^ip a$", "replacement": "ip addr", "note": "short form"}]


def question(slug: str = "memory-slow-website", category: str = "memory", **overrides) -> dict:
    data = {
        "slug": slug,
        "title": "The website is slow",
        "category": category,
        "difficulty": "beginner",
        "severity": "SEV-3",
        "environment": {"host": "web-01", "os": "Ubuntu 24.04"},
        "incident": "Pages take 20 s to load.",
        "prompt": "What do you run first?",
        "accepted": [{"exact": "free -h"}, {"regex": r"^vmstat( \d+){0,2}$", "display": "vmstat 1"}],
        "hints": ["Big picture.", "One-word command.", "Human-readable flag."],
        "explanation": "`free -h` shows memory.",
        "follow_up": ["Available vs free"],
    }
    data.update(overrides)
    return data


def write_tree(root: Path, questions: list[dict], categories=None, aliases=None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "categories.yaml").write_text(yaml.safe_dump(categories or CATEGORIES), encoding="utf-8")
    (root / "aliases.yaml").write_text(yaml.safe_dump(ALIASES if aliases is None else aliases),
                                       encoding="utf-8")
    for q in questions:
        folder = root / "questions" / q["category"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{q['slug']}.yaml").write_text(yaml.safe_dump(q), encoding="utf-8")
    return root


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"hints": ["one", "two"]}, "hints"),
        ({"accepted": [{"regex": "(", "display": "("}]}, "accepted"),
        ({"accepted": [{"regex": r"^vmstat \d+$", "display": "vmstat"}]}, "accepted"),
        ({"accepted": []}, "accepted"),
        ({"environment": {f"k{i}": "v" for i in range(7)}}, "environment"),
        ({"difficulty": "expert"}, "difficulty"),
        ({"severity": "SEV-9"}, "severity"),
        ({"category": "nope"}, "category"),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_rejects_bad_files(tmp_path, overrides, field):
    root = write_tree(tmp_path / "c", [question(**overrides)])
    with pytest.raises(ContentError) as caught:
        load_all(root)
    message = str(caught.value)
    assert field in message
    assert "memory-slow-website.yaml" in message


def test_rejects_missing_field(tmp_path):
    q = question()
    del q["prompt"]
    with pytest.raises(ContentError, match="prompt"):
        load_all(write_tree(tmp_path / "c", [q]))


def test_rejects_duplicate_slug(tmp_path):
    root = write_tree(tmp_path / "c", [question()])
    other = root / "questions" / "disk"
    other.mkdir(parents=True)
    (other / "memory-slow-website.yaml").write_text(
        yaml.safe_dump(question(category="disk")), encoding="utf-8")
    with pytest.raises(ContentError, match="duplicate"):
        load_all(root)


def test_rejects_slug_not_matching_file_name(tmp_path):
    root = write_tree(tmp_path / "c", [question()])
    (root / "questions" / "memory" / "memory-slow-website.yaml").rename(
        root / "questions" / "memory" / "other-name.yaml")
    with pytest.raises(ContentError, match="slug"):
        load_all(root)


def test_rejects_bad_alias_pattern(tmp_path):
    root = write_tree(tmp_path / "c", [question()], aliases=[{"pattern": "(", "replacement": "x", "note": ""}])
    with pytest.raises(ContentError, match="aliases.yaml"):
        load_all(root)


def test_loads_good_tree(tmp_path):
    content = load_all(write_tree(tmp_path / "c", [question()]))
    assert [c.slug for c in content.categories] == ["memory", "disk"]
    (spec,) = content.questions
    assert spec.time_limit == 600  # beginner default
    assert len(spec.hints) == 3
    assert content.aliases[0].pattern == r"^ip a$"


def test_sync_is_idempotent(app, tmp_path):
    root = write_tree(tmp_path / "c", [question(), question(slug="disk-full", category="disk")])
    with app.app_context():
        assert sync(load_all(root)) == SyncReport(created=2, updated=0, deactivated=0)
        assert sync(load_all(root)) == SyncReport(created=0, updated=0, deactivated=0)
        assert db.session.query(CommandAlias).count() == 1

        changed = question(hints=["Big picture.", "One-word command.", "Try free with -h."])
        write_tree(root, [changed])
        assert sync(load_all(root)) == SyncReport(created=0, updated=1, deactivated=0)
        q = db.session.query(Question).filter_by(slug="memory-slow-website").one()
        assert q.hint_3 == "Try free with -h."
        assert [a.value for a in q.answers] == ["free -h", r"^vmstat( \d+){0,2}$"]

        disk = db.session.query(Question).filter_by(slug="disk-full").one()
        user = make_user()
        db.session.add(Attempt(user_id=user.id, question_id=disk.id, mode="study", status="solved"))
        db.session.commit()
        (root / "questions" / "disk" / "disk-full.yaml").unlink()
        assert sync(load_all(root)) == SyncReport(created=0, updated=0, deactivated=1)
        assert db.session.query(Question).filter_by(slug="disk-full").one().is_active is False
        assert db.session.query(Attempt).filter_by(question_id=disk.id).count() == 1

        write_tree(root, [question(slug="disk-full", category="disk")])
        assert sync(load_all(root)) == SyncReport(created=0, updated=1, deactivated=0)
        assert db.session.query(Question).filter_by(slug="disk-full").one().is_active is True


def test_markdown_html_disabled(app, tmp_path):
    root = write_tree(tmp_path / "c", [question(incident="<script>x</script> **b**")])
    with app.app_context():
        sync(load_all(root))
        html = db.session.query(Question).one().incident_md
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<strong>b</strong>" in html


def test_prepare_fails_before_db_on_bad_content(monkeypatch, tmp_path):
    root = write_tree(tmp_path / "c", [question(hints=["only one"])])
    monkeypatch.setenv("LTQ_CONTENT_DIR", str(root))
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "prep.db").as_posix())
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    application = create_app("testing")
    result = application.test_cli_runner().invoke(args=["ltq", "prepare"])
    assert result.exit_code != 0
    assert "hints" in result.output
    with application.app_context():
        assert inspect(db.engine).get_table_names() == []
        db.engine.dispose()
