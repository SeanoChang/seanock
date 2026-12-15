"""Known-good answer for T1, used only to check the grader. It calls re."""
import re


def search(pattern, text):
    m = re.search(pattern, text)
    if m is None:
        return None
    return (m.span(), tuple(m.span(i) if m.group(i) is not None else None for i in range(1, m.re.groups + 1)))
