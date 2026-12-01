from backend.validators import normalize, validate_step, validate_checklist


PAGES = [
    {
        "page": 1,
        "text": "The technician shall open the manual blowdown valve and observe zero psig.",
    },
    {
        "page": 2,
        "text": "Circuit breaker CB-7 on terminal block TB-2 must be locked out.",
    },
]


def test_normalize_collapses_whitespace_and_lowercases():
    assert normalize("  Hello   WORLD\n\tx ") == "hello world x"


def test_exact_quote_passes():
    step = {"page": 1, "quote": "open the manual blowdown valve"}
    assert validate_step(step, PAGES) is True


def test_whitespace_differences_pass():
    step = {"page": 1, "quote": "open   the    manual\nblowdown valve"}
    assert validate_step(step, PAGES) is True


def test_case_differences_pass():
    step = {"page": 2, "quote": "circuit breaker cb-7 on terminal block tb-2"}
    assert validate_step(step, PAGES) is True


def test_wrong_page_fails():
    step = {"page": 2, "quote": "open the manual blowdown valve"}
    assert validate_step(step, PAGES) is False


def test_quote_not_on_any_page_fails():
    step = {"page": 1, "quote": "flux capacitor requires 1.21 gigawatts"}
    assert validate_step(step, PAGES) is False


def test_missing_page_in_manual_fails():
    step = {"page": 99, "quote": "anything"}
    assert validate_step(step, PAGES) is False


def test_missing_quote_or_page_fails():
    assert validate_step({"page": 1}, PAGES) is False
    assert validate_step({"quote": "x"}, PAGES) is False


def test_checklist_all_good_ok():
    steps = [
        {"page": 1, "quote": "open the manual blowdown valve"},
        {"page": 2, "quote": "circuit breaker cb-7"},
    ]
    result = validate_checklist(steps, PAGES)
    assert result.ok is True
    assert result.bad_index is None


def test_one_bad_step_rejects_whole_checklist():
    steps = [
        {"page": 1, "quote": "open the manual blowdown valve"},
        {"page": 2, "quote": "fictional sentence that is not on page 2"},
        {"page": 2, "quote": "circuit breaker cb-7"},
    ]
    result = validate_checklist(steps, PAGES)
    assert result.ok is False
    assert result.bad_index == 1
    assert result.reason is not None
