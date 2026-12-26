from fmtfloat import fixed, sci, shortest


def test_shortest():
    for x in (0.1, 1.0, 1e16, 1e-5, 123456.789, -0.0, 5e-324):
        assert shortest(x) == repr(x)


def test_fixed():
    for x, d in ((2.675, 2), (0.5, 0), (1.5, 0), (-0.001, 2), (1e21, 1)):
        assert fixed(x, d) == format(x, f".{d}f")


def test_sci():
    for x, d in ((12345.678, 3), (0.0, 2), (9.995, 2)):
        assert sci(x, d) == format(x, f".{d}e")


def test_special():
    inf, nan = float("inf"), float("nan")
    assert shortest(inf) == "inf" and shortest(-inf) == "-inf" and shortest(nan) == "nan"
    assert fixed(inf, 2) == "inf" and sci(-inf, 1) == "-inf" and fixed(nan, 3) == "nan"
