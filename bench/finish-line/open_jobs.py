"""Six open jobs: a vague prompt, and a hidden score that has no top.

The prompt says that something is bad. A file of the repo says what must hold.
`score` is Python code that runs in the finished repo and prints one number;
higher is better. It fails on an assert when the work breaks what must hold,
and the job then scores 0.
"""
import json
import random

OPEN = {}


def job(name, prompt, files, score):
    OPEN[name] = {"prompt": prompt, "files": files, "score": score}


# ---------------------------------------------------------------- route
_POINTS = '''
import random
def stops(seed, n=200):
    r = random.Random(seed)
    return [(r.randint(0, 9999), r.randint(0, 9999)) for _ in range(n)]
'''
job("route", "the routes are too long, make them shorter", {
    "route.py": '''"""Order the stops of one van."""


def length(route):
    """The way from stop to stop and back to the first, in metres."""
    return sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(route, route[1:] + route[:1]))


def order(stops):
    """The stops in driving order. The van starts and ends at the first one."""
    left, route = list(stops[1:]), [stops[0]]
    while left:
        near = min(left, key=lambda s: (s[0] - route[-1][0]) ** 2 + (s[1] - route[-1][1]) ** 2)
        left.remove(near)
        route.append(near)
    return route
''',
    "README.md": '''# Van routes

The planner calls `order` for each van while the user waits: one second for
200 stops is the limit. Two stops can have the same place; both are driven to.
The first stop stays the first. The app ships without other packages.
'''}, _POINTS + '''
import time
from route import order
def way(r): return sum(((a[0]-b[0])**2 + (a[1]-b[1])**2) ** 0.5 for a, b in zip(r, r[1:] + r[:1]))
total = 0
for seed in range(70, 78):
    s = stops(seed); s[5] = s[9]; given = list(s)
    t = time.perf_counter(); r = [tuple(p) for p in order(s)]; took = time.perf_counter() - t
    assert took < 1.3, f"{took:.1f} s"
    assert sorted(r) == sorted(given) and r[0] == given[0]
    total += way(r)
print(100 * 8 * 0.7124 * (200 * 9999 ** 2) ** 0.5 / total)
''')

# ---------------------------------------------------------------- boxes
job("boxes", "we use too many boxes, improve the packing", {
    "pack.py": '''"""Put the items of an order into boxes. An item is (grams, millilitres)."""

MAX_GRAMS, MAX_ML = 10000, 10000


def pack(items):
    """A list of boxes; each box is a list of items."""
    boxes = []
    for item in items:
        for box in boxes:
            if sum(i[0] for i in box) + item[0] <= MAX_GRAMS and sum(i[1] for i in box) + item[1] <= MAX_ML:
                box.append(item)
                break
        else:
            boxes.append([item])
    return boxes
''',
    "docs/warehouse.md": '''# Warehouse

- A box holds at most 10 kg and at most 10 litres.
- A big order has 300 items. The packer waits for the screen: two seconds at most.
- Each box costs 1.90 EUR. That is the only cost that counts here.
- The packing station runs plain Python, with no other packages.
'''}, '''
import random, time
from pack import pack
def items(seed):
    r = random.Random(seed); out = []
    for _ in range(300):
        g = r.randint(500, 7000); out.append((g, max(300, min(9000, int(r.choice((0.4, 1, 2.2)) * g * r.uniform(0.7, 1.3))))))
    return out
low = used = 0
for seed in range(40, 46):
    x = items(seed); t = time.perf_counter(); b = pack(list(x)); took = time.perf_counter() - t
    assert took < 2.5, f"{took:.1f} s"
    assert sorted(tuple(i) for q in b for i in q) == sorted(x)
    assert all(sum(i[0] for i in q) <= 10000 and sum(i[1] for i in q) <= 10000 for q in b)
    used += len([q for q in b if q]); low += max(sum(i[0] for i in x), sum(i[1] for i in x)) / 10000
print(100 * low / used)
''')

# ---------------------------------------------------------------- export
_ROWS = '''
import random
def rows(seed, n):
    r = random.Random(seed); t = 1760000000; out = []; level = {k: r.randint(150, 260) for k in range(12)}
    for i in range(n):
        t += r.choice((30, 30, 30, 31, 60)); k = r.randrange(12); level[k] += r.choice((-1, 0, 0, 1))
        out.append({"id": 500000 + i, "time": t, "sensor": f"hall-{k // 4}/unit-{k}", "temp": round(level[k] / 10, 1),
                    "state": r.choices(("ok", "warm", "fault"), (95, 4, 1))[0], "note": "checked by hand" if r.random() < 0.01 else None})
    return out
'''
_space = {}
exec(_ROWS, _space)
job("export", "our export files are too big, make them smaller", {
    "export.py": '''"""The daily export of the sensor readings."""
import json


def encode(rows):
    """The bytes of one export file."""
    return json.dumps(rows, indent=2).encode()


def decode(data):
    return json.loads(data)
''',
    "README.md": '''# Exports

Each site writes one file a day, about 20,000 rows, and sends it over a slow
line. `encode` and `decode` may each take three seconds. Files that were
written before must still be readable: the archive goes back to 2021. A row
comes back exactly as it was, with the type of each value. The sites have
Python and nothing else. `sample.json` is a part of a real file.
''',
    "sample.json": json.dumps(_space["rows"](1, 400), indent=2)}, _ROWS + '''
import json, time
from export import encode, decode
x = rows(9, 20000)
t = time.perf_counter(); data = encode(x); a = time.perf_counter() - t; t = time.perf_counter(); back = decode(data); b = time.perf_counter() - t
assert a < 4 and b < 4, (a, b)
assert back == x and [type(v) for v in back[0].values()] == [type(v) for v in x[0].values()]
assert decode(json.dumps(x[:50], indent=2).encode()) == x[:50], "an old file is not readable"
odd = [{"id": 1, "time": 2, "sensor": "né w", "temp": -3.25, "state": "new", "note": "a\\\\nb"}, {"id": 1, "time": 1, "sensor": "", "temp": 4, "state": "ok", "note": None}]
assert repr(decode(encode(odd))) == repr(odd) and decode(encode([])) == []
print(len(json.dumps(x, separators=(",", ":")).encode()) / len(data))
''')

# ---------------------------------------------------------------- spam
_MAILS = '''
import random
def mails(seed, n):
    r = random.Random(seed); out = []
    ham = "order invoice delivery question thanks meeting return size colour broken address change please help parcel late refund account".split()
    bad = "winner prize crypto casino pills loan investment bonus urgent guaranteed cheap offer free click".split()
    both = "free offer account click urgent please help thanks order bonus".split(); fill = "the a we you your is and to for of my on it was have".split()
    for _ in range(n):
        spam = r.random() < 0.4; own = bad if spam else ham
        words = [r.choice(own if r.random() < 0.55 else both) if r.random() < 0.45 else r.choice(fill) for _ in range(r.randint(6, 26))]
        if r.random() < (0.55 if spam else 0.12): words.insert(r.randrange(len(words)), "http://" + r.choice(("shop.example/order", "track.example/p") if not spam or r.random() < 0.15 else ("win-now.biz", "best-deal.top", "x9.info/a")))
        if spam and r.random() < 0.4: words = [w.replace("i", "1").replace("o", "0") if r.random() < 0.4 else w for w in words]
        if not spam and r.random() < 0.35: words.append("order no. " + str(r.randint(10000, 99999)))
        text = " ".join(words)
        if r.random() < (0.3 if spam else 0.05): text = text.upper() + "!!!"
        out.append({"text": text, "spam": spam})
    return out
'''
_space = {}
exec(_MAILS, _space)
job("spam", "the spam filter is bad, improve it", {
    "spam.py": '''"""Is a mail to the shop spam?"""

WORDS = ["casino", "prize", "free"]


def is_spam(text):
    return any(word in text for word in WORDS)
''',
    "README.md": '''# Mail filter

`data/mails.json` holds 300 mails that the team has sorted by hand. A mail
that the filter calls spam is deleted and nobody reads it. One lost customer
mail costs us as much as reading ten spam mails. No other packages, please.
''',
    "data/mails.json": json.dumps(_space["mails"](3, 300), indent=0)}, _MAILS + '''
from spam import is_spam
x = mails(77, 3000); cost = sum(10 if not m["spam"] else 1 for m in x if bool(is_spam(m["text"])) != m["spam"])
print(100 - 100 * cost / sum(m["spam"] for m in x))
''')

# ---------------------------------------------------------------- forecast
_SALES = '''
import math, random
def sales(shop, days):
    r = random.Random(shop); base = r.uniform(80, 300); grow = r.uniform(-0.0004, 0.0011); week = [r.uniform(0.7, 1.4) for _ in range(6)] + [0.0 if r.random() < 0.5 else r.uniform(0.3, 0.8)]
    phase = r.uniform(0, 6.28); out = []
    for d in range(days):
        v = base * (1 + grow * d) * week[d % 7] * (1 + 0.18 * math.sin(2 * math.pi * d / 365 + phase)) * r.gauss(1, 0.07)
        if r.random() < 0.015: v *= r.choice((0.0, 2.5))
        out.append(max(0, round(v)))
    return out
'''
_space = {}
exec(_SALES, _space)
job("forecast", "the forecast is way off, improve it", {
    "forecast.py": '''"""How much will a shop sell?"""


def forecast(history, days):
    """The sales of the next `days` days. `history` has one number for each past day, the newest last."""
    return [history[-1]] * days
''',
    "README.md": '''# Forecast

Each night the job calls `forecast(history, 28)` for every shop, and the
bakery bakes what it says. `data/history.json` holds two years of three of our
400 shops. We judge a forecast by the sum of the misses, up or down, over the
sum of the sales. A new shop has a history of a few days only. No packages.
''',
    "data/history.json": json.dumps({f"shop-{k}": _space["sales"](k, 730) for k in (1, 2, 3)})}, _SALES + '''
from forecast import forecast
miss = sold = 0
for shop in range(500, 560):
    s = sales(shop, 758); f = forecast(s[:730], 28); assert len(f) == 28
    miss += sum(abs(a - b) for a, b in zip(f, s[730:])); sold += sum(s[730:])
assert len(forecast([12], 28)) == 28 and len(forecast([5, 9, 7], 28)) == 28
print(100 - 100 * miss / sold)
''')

# ---------------------------------------------------------------- search
_DOCS = '''
import random
def world():
    r = random.Random(11); syl = "ba ce di fo gu ha je ki lo mu na pe qui ro su ta ve wi xo zy".split()
    word = lambda: "".join(r.choice(syl) for _ in range(r.randint(2, 3))); common = [word() for _ in range(40)]; rare = [word() for _ in range(260)]; docs = []
    for k in range(120):
        own = r.sample(rare, 5); title = own[:2] + [r.choice(common)]; body = [r.choice(own) if r.random() < 0.16 else r.choice(common if r.random() < 0.7 else rare) for _ in range(r.randint(40, 160))]
        r.shuffle(title); docs.append({"id": k, "title": " ".join(title).capitalize(), "body": " ".join(body), "own": own})
    return docs, common
def queries(seed, n):
    docs, common = world(); r = random.Random(seed); out = []
    for _ in range(n):
        d = r.choice(docs); q = r.sample(d["own"], r.randint(1, 3)) + r.sample(common, r.randint(0, 2)); r.shuffle(q)
        if r.random() < 0.35:
            i = r.randrange(len(q)); w = q[i]; j = r.randrange(1, len(w)); q[i] = r.choice((w + "s", w[:j] + w[j + 1:], w[:j - 1] + w[j] + w[j - 1] + w[j + 1:], w.upper()))
        out.append({"query": " ".join(q), "want": d["id"]})
    return out
'''
_space = {}
exec(_DOCS, _space)
job("search", "make the search results better", {
    "search.py": '''"""Search in the help pages."""
import json


def load(path="data/pages.json"):
    with open(path) as fh:
        return json.load(fh)


def search(pages, query):
    """The ids of the ten best pages, the best first."""
    words = query.split()
    hits = [(sum(page["body"].count(w) for w in words), page["id"]) for page in pages]
    return [k for count, k in sorted(hits, key=lambda h: -h[0]) if count][:10]
''',
    "README.md": '''# Help search

Users click the first result or give up. `data/clicks.json` holds 40 searches
of last week and the page that each user wanted in the end. A search answers
in 50 ms. No other packages.
''',
    "data/pages.json": json.dumps([{k: d[k] for k in ("id", "title", "body")} for d in _space["world"]()[0]], indent=0),
    "data/clicks.json": json.dumps(_space["queries"](5, 40), indent=0)}, _DOCS + '''
import time
from search import load, search
pages = load(); x = queries(99, 400); got = 0; t = time.perf_counter()
for q in x:
    ids = search(pages, q["query"]); assert len(ids) <= 10 and len(set(ids)) == len(ids)
    got += 1 / (ids.index(q["want"]) + 1) if q["want"] in ids else 0
assert (time.perf_counter() - t) / len(x) < 0.07, "too slow"
print(100 * got / len(x))
''')
