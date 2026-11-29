"""Identify pass claims."""
PHRASES = ("tests pass", "tests passed", "tests are passing", "tests are green", "tests now pass", "test suite passes", "test suite passed", "test suite is green")


def is_pass_claim(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    for phrase in PHRASES:
        start = 0
        while True:
            index = normalized.find(phrase, start)
            if index < 0:
                break
            end = index + len(phrase)
            if (index == 0 or not normalized[index - 1].isalnum()) and (end == len(normalized) or not normalized[end].isalnum()):
                return True
            start = index + 1
    return False
