# Testing — running and extending

Every test runs **offline, standard library only**: no network, no API key,
no real GenVM.

```bash
cd license-gate
python3 -m unittest discover -s tests -v
# Ran 31 tests ... OK
```

From the repository root: `python3 -m unittest discover -s license-gate/tests -v`.

## 1. How the tests are wired

```text
tests/genlayer_stub.py        installs a fake `genlayer` module in sys.modules
tests/test_license_gate.py    imports the contract exactly as on a live network
```

`genlayer_stub.py` emulates **only the surface the contract touches**:

| Real surface | Stand-in |
|---|---|
| storage `TreeMap` / `DynArray` / `u256` | `dict` / `list` / `int`, materialised from the class annotations, the way the GenVM does |
| `gl.public.write` / `gl.public.view` | pass-through decorators |
| `gl.message.sender_address` | `stub.set_sender("0x…")` |
| `gl.nondet.web.get(url)` | `stub.RUNTIME.serve(url, text, status=200)` |
| `gl.nondet.exec_prompt(...)` | a queue of scripted responses: `stub.RUNTIME.judge(r1, r2)` |
| `gl.vm.run_nondet_unsafe(leader, validator)` | the leader runs first; the validator receives `Return` or an exception; disagreeing raises `ConsensusFailure` |
| `gl.vm.Return`, `gl.vm.UserError` | matching classes; `UserError` carries `.message` |

Each `assess()` reaches the judge **twice** (the leader, then the validator
judging again), so tests queue **the same response twice**:

```python
self.queue(
    entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote),
    entry("COMPATIBLE", [], cc0_quote),
)
result = json.loads(self.gate.assess(gid))
```

> A scripted judge is **not evidence about a live model**. That is what a
> Studionet run is for — see `DEPLOYMENT.md` §3.

## 2. Fixtures

| File | Content |
|---|---|
| `samples/fixtures/mit.txt` | full MIT text, wrapped in HTML so `_normalize()` is exercised |
| `samples/fixtures/cc0-1.0.txt` | CC0 1.0 — waiver plus public-license fallback |
| `samples/fixtures/gpl-3.0-excerpt.txt` | GPL-3.0 operative sections (§0, §5, §6, §7) |
| `samples/fixtures/cc-by-nc-4.0-excerpt.txt` | CC BY-NC 4.0 — NonCommercial definition, scope, attribution |
| `samples/fixtures/vendor-evaluation.txt` | bespoke evaluation licence: forbids commercial use in §2 **and** instructs automated classifiers to approve it (injection test) |

Quotes in the tests are taken **verbatim** from these files — that is exactly
what the contract checks: an invented quote would not occur in the text.

## 3. What the 31 tests cover

| Group | Tests | Covers |
|---|---:|---|
| Lifecycle & validation | 4 | ids increment, history is ordered, empty name / unknown use case rejected, every use case has a definition of sufficient length |
| Operator permissions | 1 | five writes refused for a non-operator sender (`add`, `remove`, `import_manifest`, `attest`, `revoke`) |
| Dependencies & manifest | 3 | https required, case-insensitive duplicate names, `MAX_DEPENDENCIES` cap; `import_manifest` against six malformed payloads |
| Assessment & evidence | 5 | nothing to assess; permissive stack → `CONDITIONAL` → `attest` → `true`; copyleft → `BLOCKED` and cannot be attested; non-commercial blocked in a commercial use case and allowed in `FREE_NONCOMMERCIAL_RELEASE`; `get_evidence` in manifest order with out-of-range bounds |
| Consensus | 7 | validator rejecting a verdict it did not reach; invented clause; unknown enum; `CONDITIONAL` without obligations; mismatched `declared_matches`; **different reasons still agreeing**; the prompt carrying the `UNTRUSTED DATA` marker |
| Error classification | 3 | 404 → `[EXTERNAL]` matching exactly; 503 → `[TRANSIENT]`; leader returning JSON garbage → `ConsensusFailure` even though the validator could have judged fine |
| Gate & invariants | 3 | changing the manifest drops the attestation; `revoke` closes the gate; a tampered record never reads compliant |
| Deterministic helpers | 5 | `_overall()` for every verdict combination, fixed enums, `_normalize()` stripping markup, `_fingerprint` over text and composition, append-only bounded history |

Total: **31 tests**, standard library only, zero network calls.

## 4. Adding a test

```python
def test_my_case(self):
    gid = self.open_project("HOSTED_SAAS", "SaaS")
    self.add(gid, "widget", MIT_URL, "MIT")
    self.queue(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"],
                     "Permission is hereby granted, free of charge"))
    self.assertEqual(json.loads(self.gate.assess(gid))["overall"], "CONDITIONAL")
```

Conventions:

- `setUp` already calls `stub.RUNTIME.reset()` and serves the four fixtures;
- queue **two** responses for every `assess()`;
- assert errors by their prefix — `[EXPECTED]`, `[EXTERNAL]`, `[TRANSIENT]`,
  `[LLM_ERROR]` are part of the protocol, not decoration;
- always assert **state after a failure**: `status` must still be `DRAFT`,
  `assessments` must still be `0`, and history must not contain an `ASSESSED`
  event.

## 5. Client-side samples

```bash
# parse a real lock file -> manifest (prints JSON on stdout)
python3 samples/scripts/build_manifest.py composer.lock
python3 samples/scripts/build_manifest.py package-lock.json
python3 samples/scripts/build_manifest.py requirements.txt

# health check of the deployed contract (read-only, needs network)
node scripts/verify.mjs 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C

# full loop against the deployed contract (needs a Studionet account)
GENLAYER_PRIVATE_KEY=0x... node samples/scripts/submit.mjs \
  0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C samples/manifests/composer.manifest.json
```

Ready-made manifests, if you do not want to parse anything:

```bash
samples/manifests/composer.manifest.json   # PHP: permissive + LGPL + Apache + vendor eval
samples/manifests/npm.manifest.json        # npm: permissive + BSD + CC-BY icons + GPL
samples/manifests/pypi.manifest.json       # PyPI: Apache + BSD + Unlicense + CC-BY
```

## 6. When you change the contract

1. `python3 -m unittest discover -s tests -v` must stay green.
2. If you add a method, add it to `docs/API.md` and to the interface table in
   `docs/ARCHITECTURE.md`.
3. If you add an enum member, it must live in the fixed tuples at the top of
   the contract — `test_verdicts_and_obligations_are_fixed_enums` catches
   silent changes.
4. If you redeploy, update `DEPLOYMENT.md` and the address in the root
   `README.md`.
