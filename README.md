# Plural Probe

A localization team can exercise every plural category in its test data and still miss a mix-up between two languages. For example, Ukrainian and Polish both select the same categories at 0, 1, 2, 3, 11 and 100. Swap their rule sets and those tests still pass. At **21** Ukrainian selects `one` and Polish selects `many`.

[Plural Probe](contracts/plural_probe.py) is a GenLayer Intelligent Contract that finds the smallest set of extra counts needed to expose these differences while retaining existing tests.

## Try the finalized example

[Studionet contract](https://explorer-studio.genlayer.com/address/0x7711B99F19C2B1d325A8AF7B3DD1406B3526B60e) · [Deployment](https://explorer-studio.genlayer.com/tx/0x8c9dd84f92b63a82e11bdf1a7fdb1af98fe540f6536d000a3eeb4443ed1cafa8) · [Capture](https://explorer-studio.genlayer.com/tx/0x97f0945359e10b39f445339e22d7b188c38619835927e2e3bce0a72032f9b1c3)

The call `capture("uk,ar,pl", "0,1,2,3,5,11,12,21,22,100,101,102,103")` returned this table ID.

```text
5f838bc5095bc82b77b797b993b629897f99d6c03c29adc806d56a66d75210a0
```

Pass the ID and one string to `extend(table_id, tested)`. These are read-only calls.

| Tested counts | Status | Add | Reason |
| --- | --- | --- | --- |
| Empty string | EXPAND | 0, 1, 2, 3, 11, 101 | A minimum suite for the 13 candidates |
| 0,1,2,3,11,100 | EXPAND | 21 | Only the distinction between Polish and Ukrainian is missing |
| 0,1,2,3,11,100,21 | COVERED | None | All observed goals met |
| 24 | INVALID_TESTS | — | Outside the captured sample |

## What consensus establishes

1. Supply 1–5 unique exact locale keys and 1–14 distinct integers from 0 through 999999999 as comma-separated lists. Use plain decimal notation without leading zeros. There is no locale fallback.
2. The leader and validators independently fetch the same [Unicode CLDR 47.0.0 cardinal rules](https://raw.githubusercontent.com/unicode-org/cldr-json/47.0.0/cldr-json/cldr-core/supplemental/plurals.json). A restricted parser evaluates integer predicates, ranges and remainders. Missing rows, unsupported syntax, duplicate fields and overlaps at sampled counts cause the capture to fail.
3. Validators compare the entire normalized category matrix. Changes to illustrative rule examples do not affect it. The ID commits to the schema, source URL, sorted counts and matrix. Anyone can capture a sample. `find_table(locales, counts)` returns its latest ID and `get_table(table_id)` returns the stored JSON. Both return an empty string for a miss. Keep an ID to pin a specific result.

Validators share an upstream source. Their agreement cannot guarantee that the upstream data is correct. The result covers the supplied integer sample only. It says nothing about fractions, ordinals, other counts or the quality of a translation. See [Unicode plural rules](https://www.unicode.org/reports/tr35/tr35-numbers.html#Language_Plural_Rules).

## Why the extension is minimal

Each count covers its category for each language and every pair of languages whose labels differ at that count. The contract removes goals already met by the submitted tests and represents the rest as bits. It checks unused count combinations in increasing size, breaking ties by ascending numeric order. The first complete cover is optimal, with at most 16,384 subsets to consider. `essential_for` lists the goals lost if a selected addition is removed from this particular solution. Unknown IDs return `UNKNOWN_TABLE`.

The tests compare every possible starting suite on a seven-count sample with an independent search. They also check validator disagreement, rollback, malformed inputs and source errors. [The fixture](tests/rules.json) is a subset of Unicode CLDR 47.0.0 distributed under the [Unicode License](tests/UNICODE-LICENSE.txt).

## Local verification

Run from the repository root using Python 3.12. The initial GenVM bundle download requires network access.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
export GENVM_VERSION=v0.2.16
genvm-lint check contracts/plural_probe.py
python -m pytest -q
```

The 28 tests run in GLSim with controlled responses. The [Studionet record](examples/studionet.json) comes from a separate run with normal consensus. It includes the source SHA-256, transaction hashes, arguments and expected results from finalized state. Use the `reads` array to replay the views without sending a transaction. JSON strings are decoded in the recorded results.
