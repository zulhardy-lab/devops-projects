import pytest

from linux_quiz.services.answer_matcher import (
    MAX_ANSWER_LEN,
    Alias,
    AnswerSpec,
    AnswerTooLong,
    apply_aliases,
    clean,
    match,
    normalize,
)

SERVICE_ALIAS = Alias(r"^service (\S+) (status|start|stop|restart)$", r"systemctl \2 \1")
IP_A_ALIAS = Alias(r"^ip a$", "ip addr")

FREE_EXACT = AnswerSpec(id=1, kind="exact", value="free -h", display="free -h")
VMSTAT_REGEX = AnswerSpec(id=2, kind="regex", value=r"^vmstat( \d+){0,2}$", display="vmstat 1 5")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  FREE   -h ", "free -h"),
        ("$ sudo sudo free -h;", "free -h"),
        ("# systemctl status nginx", "systemctl status nginx"),
        ("free\t-h\r\n", "free -h"),
        ("free\t\t-h", "free -h"),
        ("$ free -h", "free -h"),
        ("sudo sudo free -h", "free -h"),
        ("sudo  sudo   free -h", "free -h"),
        ("free -h ;", "free -h"),
        ("", ""),
        ("   ", ""),
        ("\r\n", ""),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("grep ’error’ x", "grep 'error' x"),
        ("grep ‘error’ x", "grep 'error' x"),
        ("grep “error” x", 'grep "error" x'),
        ("free\t-h\r\n", "free\t-h  "),
        ("a\x00b\x1bc\x7f", "abc"),
        ("", ""),
    ],
)
def test_clean_maps_quotes_and_strips_control_chars(raw, expected):
    assert clean(raw) == expected


def test_clean_accepts_max_length():
    text = "x" * MAX_ANSWER_LEN
    assert MAX_ANSWER_LEN == 200
    assert clean(text) == text


@pytest.mark.parametrize("raw", ["x" * 201, "a" * 10 * 1024])
def test_clean_rejects_long(raw):
    with pytest.raises(AnswerTooLong):
        clean(raw)


def test_length_counted_after_control_chars_removed():
    raw = "x" * MAX_ANSWER_LEN + "\x00\x1b" * 50
    assert clean(raw) == "x" * MAX_ANSWER_LEN


def test_answer_too_long_is_value_error():
    assert issubclass(AnswerTooLong, ValueError)


def test_normalize_and_match_reject_long_input():
    raw = "a" * 10 * 1024
    with pytest.raises(AnswerTooLong):
        normalize(raw)
    with pytest.raises(AnswerTooLong):
        match(raw, [FREE_EXACT], [])


@pytest.mark.parametrize(
    ("aliases", "text", "expected"),
    [
        ([SERVICE_ALIAS], "service nginx status", "systemctl status nginx"),
        ([IP_A_ALIAS], "ip a", "ip addr"),
        ([IP_A_ALIAS], "ip addr show", "ip addr show"),
        ([SERVICE_ALIAS, IP_A_ALIAS], "ip a", "ip addr"),
        ([], "ip a", "ip a"),
    ],
)
def test_aliases(aliases, text, expected):
    assert apply_aliases(text, aliases) == expected


def test_each_alias_applied_once_in_order():
    first = Alias(r"^a$", "b")
    second = Alias(r"^b$", "c")
    assert apply_aliases("a", [first, second]) == "c"
    # Reversed order: "a" does not match "^b$", then becomes "b"; "^b$" is not revisited.
    assert apply_aliases("a", [second, first]) == "b"


@pytest.mark.parametrize(
    ("raw", "expected_match", "expected_normalized"),
    [
        ("Free -H", FREE_EXACT, "free -h"),
        ("vmstat 1 5", VMSTAT_REGEX, "vmstat 1 5"),
        ("vmstat -s", None, "vmstat -s"),
        ("", None, ""),
    ],
)
def test_match_exact_and_regex(raw, expected_match, expected_normalized):
    result = match(raw, [FREE_EXACT, VMSTAT_REGEX], [])
    assert result.matched == expected_match
    assert result.normalized == expected_normalized


def test_alias_makes_equivalent_match():
    answer = AnswerSpec(id=3, kind="exact", value="systemctl status nginx", display="systemctl status nginx")
    result = match("sudo service nginx status", [answer], [SERVICE_ALIAS])
    assert result.matched == answer
    assert result.normalized == "systemctl status nginx"


def test_exact_stored_value_is_normalized_and_aliased():
    answer = AnswerSpec(id=4, kind="exact", value="Service nginx status", display="service nginx status")
    assert match("systemctl status nginx", [answer], [SERVICE_ALIAS]).matched == answer


def test_no_partial_regex_match():
    answer = AnswerSpec(id=5, kind="regex", value=r"^free -h$", display="free -h")
    assert match("free -h; rm -rf /", [answer], []).matched is None


def test_exact_checked_before_regex_then_list_order():
    regex_first = AnswerSpec(id=6, kind="regex", value=r"free .*", display="free")
    exact_second = AnswerSpec(id=7, kind="exact", value="free -h", display="free -h")
    assert match("free -h", [regex_first, exact_second], []).matched == exact_second
    other_regex = AnswerSpec(id=8, kind="regex", value=r"free -.", display="free")
    assert match("free -m", [regex_first, other_regex], []).matched == regex_first


def test_empty_answer_never_matches():
    match_anything = AnswerSpec(id=9, kind="regex", value=r".*", display="anything")
    result = match("", [match_anything], [])
    assert result == match("  \r\n", [match_anything], [])
    assert result.normalized == ""
    assert result.matched is None


def test_unicode_quotes_match_ascii_answer():
    answer = AnswerSpec(id=10, kind="exact", value="grep 'error' /var/log/syslog", display="")
    assert match("grep ’error’ /var/log/syslog", [answer], []).matched == answer


def test_line_break_inside_answer_separates_words():
    assert normalize("free\n-h") == "free -h"
    assert normalize("free\r\n-h") == "free -h"


@pytest.mark.parametrize("raw", ["$", "$ ", "#", "sudo", "sudo ", "$ sudo sudo"])
def test_prompt_or_sudo_alone_is_empty(raw):
    assert normalize(raw) == ""


def test_sudo_prefix_needs_a_word_boundary():
    assert normalize("sudoku -h") == "sudoku -h"


@pytest.mark.parametrize(("raw", "expected"), [
    ("sudo -l", "sudo -l"),
    ("$ sudo --list", "sudo --list"),
    ("sudo -u postgres psql", "sudo -u postgres psql"),
    ("sudo sudo -l", "sudo -l"),
])
def test_sudo_followed_by_its_own_option_is_kept(raw, expected):
    # "sudo -l" is a sudo command, not a prefix: stripping it would leave "-l".
    assert normalize(raw) == expected


@pytest.mark.parametrize("raw", ["free\u200b -h", "\ufefffree -h", "free\u200c\u200d -h", "free -h\u2060"])
def test_zero_width_characters_are_removed(raw):
    # Some chat apps and web pages add these invisibly when a command is copied.
    assert normalize(raw) == "free -h"
