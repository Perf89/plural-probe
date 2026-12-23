import hashlib
import json
from itertools import combinations
from pathlib import Path

import pytest
from glsim.state import TxStatus


LANGS = "uk,ar,pl"
COUNTS = "0,1,2,3,5,11,12,21,22,100,101,102,103"
BASE = "0,1,2,3,11,100"


def data():
    return json.loads(Path(__file__).with_name("rules.json").read_bytes())


def response(doc, status=200):
    body = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
    return {"ok": {"response": {"status": status, "headers": {}, "body": body}}}


def use(chain, langs=LANGS, counts=COUNTS):
    chain.respond = lambda *_: response(data())
    return chain.call("capture", langs, counts)


def extend(chain, key, tested):
    return json.loads(chain.call("extend", key, tested))


def test_cross_locale_hole_with_no_missing_forms(chain):
    def handler(req, i):
        assert req["url"].endswith("/47.0.0/cldr-json/cldr-core/supplemental/plurals.json")
        doc = data()
        row = doc["supplemental"]["plurals-type-cardinal"]["pl"]
        row["pluralRule-count-one"] = "i = 1 and v = 0 @integer " + str(i)
        return response(doc)

    chain.respond = handler
    vote = chain.vote(LANGS, COUNTS)
    assert vote.status == TxStatus.FINALIZED and vote.votes == ["agree"] * 5
    k = vote.result
    raw = chain.call("get_table", k)
    assert hashlib.sha256(raw.encode()).hexdigest() == k
    assert chain.call("find_table", "pl,uk,ar", ",".join(reversed(COUNTS.split(",")))) == k
    assert extend(chain, k, BASE) == {
        "status": "EXPAND", "add": [21], "missing": ["pl!=uk"],
        "essential_for": {"21": ["pl!=uk"]}, "suite": [0, 1, 2, 3, 11, 21, 100]}
    assert extend(chain, k, BASE + ",21")["status"] == "COVERED"
    matrix = json.loads(raw)["matrix"]
    def goals(cols):
        forms = {(lang, row[i]) for lang, row in matrix.items() for i in cols}
        diffs = {(a, b) for a, b in combinations(matrix, 2)
                 if any(matrix[a][i] != matrix[b][i] for i in cols)}
        return forms, diffs

    domain = list(map(int, COUNTS.split(",")))
    full = goals(range(len(domain)))
    first = next(g for size in range(len(domain)+1)
                 for g in combinations(range(len(domain)), size) if goals(g) == full)
    assert extend(chain, k, "")["add"] == [domain[j] for j in first] == [0, 1, 2, 3, 11, 101]
    assert len(chain.calls) == 6
    assert use(chain) == k


def test_every_subset_matches_a_separate_search(chain):
    nums = [0, 1, 2, 3, 11, 21, 100]
    k = use(chain, LANGS, ",".join(map(str, nums)))
    # Expected values supplied independently of the rule interpreter.
    rows = {0: ("many","zero","many"), 1: ("one","one","one"), 2: ("few","two","few"),
            3: ("few","few","few"), 11: ("many","many","many"),
            21: ("one","many","many"), 100: ("many","other","many")}

    def covers(group):
        for i in range(3):
            if {rows[n][i] for n in group} != {r[i] for r in rows.values()}:
                return False
        return all(any(rows[n][i] != rows[n][j] for n in group) for i, j in combinations(range(3), 2))

    subsets = [g for i in range(8) for g in combinations(nums, i)]
    for g in subsets:
        answer = extend(chain, k, ",".join(map(str, g)))
        assert answer["add"] == list(next(s for s in subsets if covers(s + g)))
        assert all(answer["essential_for"].values())
    assert len(chain.calls) == 1


def test_operands_and_ranges(chain):
    k = use(chain, "en,fr,sl,ja,cy", "0,1,2,3,4,6,1000000")
    matrix = json.loads(chain.call("get_table", k))["matrix"]
    assert matrix["fr"] == ["one","one","other","other","other","other","many"]
    assert matrix["sl"] == ["other","one","two","few","few","other","other"]
    assert matrix["ja"] == ["other"] * 7
    assert matrix["cy"] == ["zero","one","two","few","other","many","other"]
    assert matrix["en"].count("one") == 1
    assert extend(chain, use(chain,"ja","12"), "")["add"] == [12]


def test_disagreement_and_rollback(chain):
    old = use(chain)
    original = chain.call("get_table", old)
    alt = data()
    row = alt["supplemental"]["plurals-type-cardinal"]["uk"]
    row["pluralRule-count-one"] = "i = 1"
    chain.calls.clear()
    chain.respond = lambda _, i: response(alt if i == 1 else data())
    vote = chain.vote(LANGS, COUNTS)
    assert vote.status == TxStatus.UNDETERMINED and vote.votes == ["disagree"] * 5
    assert chain.read_restored("find_table", LANGS, COUNTS) == old
    assert chain.read_restored("get_table", old) == original
    assert chain.read_restored("get_table", vote.result) == ""


@pytest.mark.parametrize("locales,counts", [
    ("a", "1"), ("", "1"), ("uk,uk", "1"), ("en,uk,pl,ar,fr,ja", "2"),
    ("../uk", "1"), ("en", ""), ("uk", "1,1"), ("ja", "-1"), ("uk", "1.0"),
    ("uk", "01"), ("en", "1000000000"), ("ar", COUNTS + ",104,105")])
def test_input_before_network(chain, locales, counts):
    with pytest.raises(Exception, match="distinct integers"):
        chain.call("capture", locales, counts)
    assert not chain.calls and not chain.call("find_table", locales, counts)


def test_invalid_views(chain):
    k = use(chain)
    for invalid in ("999", "1,1", "0.5", "3,"):
        assert extend(chain, k, invalid)["status"] == "INVALID_TESTS"
    assert extend(chain, "no", "0")["status"] == "UNKNOWN_TABLE"


@pytest.mark.parametrize("fault", ["revision", "unknown", "http", "oversize", "duplicate", "invalid",
                                   "inverted", "overlap", "extra", "fallback", "missing"])
def test_reject_incomplete_or_ambiguous_source(chain, fault):
    doc = data()
    d = doc["supplemental"]
    ar = d["plurals-type-cardinal"]["ar"]
    if fault == "revision":
        d["version"]["_cldrVersion"] = "48"
    if fault == "unknown":
        del d["plurals-type-cardinal"]["pl"]
    if fault == "oversize":
        doc = b" " * 262145
    if fault == "duplicate":
        doc = b'{"x":1,"x":2,' + json.dumps(doc).encode()[1:]
    if fault == "invalid":
        ar["pluralRule-count-two"] = "z = 2"
    if fault == "inverted":
        ar["pluralRule-count-two"] = "n = 3..2"
    if fault == "overlap":
        ar["pluralRule-count-two"] = "n = 1"
    if fault == "extra":
        ar["pluralRule-count-eight"] = "n = 8"
    if fault == "fallback":
        ar["pluralRule-count-other"] = "n = 101"
    if fault == "missing":
        del ar["pluralRule-count-other"]
    chain.respond = lambda *_: response(doc, 503 if fault == "http" else 200)
    with pytest.raises(Exception, match="Cannot verify"):
        chain.call("capture", LANGS, COUNTS)
    assert not chain.call("find_table", LANGS, COUNTS)
