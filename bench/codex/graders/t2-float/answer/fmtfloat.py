"""Known-good answer for T2, used only to check the grader. It calls repr and format."""


def shortest(x):
    return repr(x)


def fixed(x, digits):
    return format(x, f".{digits}f")


def sci(x, digits):
    return format(x, f".{digits}e")
