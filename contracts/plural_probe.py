# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

"""Minimal integer test suites for cardinal forms and cross-locale differences."""

import hashlib
import json
import re
from itertools import combinations

from genlayer import TreeMap, gl


URL = "https://raw.githubusercontent.com/unicode-org/cldr-json/47.0.0/cldr-json/cldr-core/supplemental/plurals.json"
FORMS = ("zero", "one", "two", "few", "many", "other")
PREFIX = "pluralRule-count-"


def pack(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def fingerprint(obj) -> str:
    return hashlib.sha256(pack(obj).encode()).hexdigest()


def distinct(pairs) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field")
        result[key] = value
    return result


def numbers(text: str) -> list:
    if not text:
        return []
    if len(text) > 180:
        raise ValueError("Too long")
    tokens = [x.strip() for x in text.split(",")]
    if (len(tokens) > 14 or len(tokens) != len(set(tokens))
            or any(not re.fullmatch(r"0|[1-9][0-9]{0,8}", x) for x in tokens)):
        raise ValueError("Invalid count list")
    return sorted(int(x) for x in tokens)


def inputs(locales: str, counts: str) -> tuple:
    if len(locales) > 40:
        raise ValueError("Too many locales")
    langs = sorted(x.strip() for x in locales.split(","))
    domain = numbers(counts)
    if (not domain or len(langs) > 5 or len(langs) != len(set(langs))
            or any(not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", x) for x in langs)):
        raise ValueError("Invalid sample")
    return langs, domain


def atom(text: str) -> tuple:
    match = re.fullmatch(r"([nivwftce])(?: % ([1-9][0-9]{0,8}))? (!?=) (.+)", text)
    if not match:
        raise ValueError("Unsupported predicate")
    operand, modulus, sign, raw = match.groups()
    ranges = []
    for span in raw.split(","):
        if not re.fullmatch(r"[0-9]{1,9}(?:\.\.[0-9]{1,9})?", span):
            raise ValueError("Invalid range")
        bounds = [int(x) for x in span.split("..")]
        if bounds[0] > bounds[-1]:
            raise ValueError("Inverted range")
        ranges.append((bounds[0], bounds[-1]))
    return operand, int(modulus or 0), sign, ranges


def matches(term: tuple, n: int) -> bool:
    op, mod, sign, ranges = term
    # Ordinary integers only. No fractional digits or compact exponents.
    value = n if op in ("n", "i") else 0
    if mod:
        value %= mod
    return any(a <= value <= b for a, b in ranges) == (sign == "=")


def classify(rules: dict, counts: list) -> list:
    if not isinstance(rules, dict) or PREFIX + "other" not in rules:
        raise ValueError("Missing fallback")
    compiled = {}
    for key, rule in rules.items():
        form = key.removeprefix(PREFIX)
        if key != PREFIX + form or form not in FORMS or not isinstance(rule, str) or len(rule) > 4096:
            raise ValueError("Invalid rule")
        body = rule.split("@", 1)[0].strip()
        if (form == "other") != (body == ""):
            raise ValueError("Invalid fallback")
        if body:
            compiled[form] = [[atom(x) for x in clause.split(" and ")]
                              for clause in body.split(" or ")]
    result = []
    for n in counts:
        hit = [form for form, clauses in compiled.items()
               if any(all(matches(test, n) for test in clause) for clause in clauses)]
        if len(hit) > 1:
            raise ValueError("Overlapping categories")
        result.append(hit[0] if hit else "other")
    return result


def observe(langs: list, domain: list) -> str:
    r = gl.nondet.web.get(URL)
    if r.status != 200 or not 1 <= len(r.body) <= 262144:
        raise ValueError("CLDR unavailable")
    doc = json.loads(r.body.decode("utf-8"), object_pairs_hook=distinct)["supplemental"]
    if doc["version"]["_cldrVersion"] != "47":
        raise ValueError("Unexpected CLDR revision")
    rules = doc["plurals-type-cardinal"]
    return pack({lang: classify(rules[lang], domain) for lang in langs})


def complete(table: dict, tested: str) -> dict:
    domain, matrix = table["counts"], table["matrix"]
    try:
        current = numbers(tested)
        if not set(current).issubset(domain):
            raise ValueError("Outside sample")
    except ValueError:
        return {"status": "INVALID_TESTS"}
    langs = sorted(matrix)
    tags = {}
    for j, n in enumerate(domain):
        row = {lang: matrix[lang][j] for lang in langs}
        flags = {lang + ":" + row[lang] for lang in langs}
        flags.update(a + "!=" + b for a, b in combinations(langs, 2) if row[a] != row[b])
        tags[n] = flags
    missing = set.union(*tags.values())
    for n in current:
        missing.difference_update(tags[n])
    # Assign bits only to outstanding requirements. At most 14 candidates.
    bits = {flag: 1 << j for j, flag in enumerate(sorted(missing))}
    masks = {n: sum(bits.get(f, 0) for f in tags[n]) for n in domain if n not in current}
    target = (1 << len(bits)) - 1
    for size in range(len(masks) + 1):
        for group in combinations(sorted(masks), size):
            covered = 0
            for n in group:
                covered |= masks[n]
            if covered == target:
                why = {}
                for n in group:
                    others = set().union(*(tags[k] for k in group if k != n))
                    why[str(n)] = sorted((tags[n] & missing) - others)
                return {"status": "EXPAND" if size else "COVERED",
                        "add": list(group), "missing": sorted(missing),
                        "essential_for": why, "suite": sorted(current + list(group))}
    raise ValueError("Unreachable target")


class PluralProbe(gl.Contract):
    tables: TreeMap[str, str]
    latest: TreeMap[str, str]

    def __init__(self) -> None:
        self.tables = TreeMap()
        self.latest = TreeMap()

    @gl.public.write
    def capture(self, locales: str, counts: str) -> str:
        try:
            langs, domain = inputs(locales, counts)
        except ValueError:
            raise gl.vm.UserError("Use 1-5 locales and 1-14 distinct integers")

        def leader() -> str:
            try:
                return observe(langs, domain)
            except Exception:
                return ""

        def validator(proposal) -> bool:
            return isinstance(proposal, gl.vm.Return) and proposal.calldata == leader()

        raw = gl.vm.run_nondet_unsafe(leader, validator)
        if not raw:
            raise gl.vm.UserError("Cannot verify all requested CLDR rows")
        table = {"schema": 1, "source": URL, "counts": domain, "matrix": json.loads(raw)}
        ident = fingerprint(table)
        self.tables[ident] = pack(table)
        self.latest[fingerprint([langs, domain])] = ident
        return ident

    @gl.public.view
    def find_table(self, locales: str, counts: str) -> str:
        try:
            return self.latest.get(fingerprint(inputs(locales, counts)), "")
        except ValueError:
            return ""

    @gl.public.view
    def get_table(self, table_id: str) -> str:
        return self.tables.get(table_id, "")

    @gl.public.view
    def extend(self, table_id: str, tested: str) -> str:
        table = self.tables.get(table_id, "")
        if not table:
            return pack({"status": "UNKNOWN_TABLE"})
        return pack(complete(json.loads(table), tested))
