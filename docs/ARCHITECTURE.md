# Architecture — comparison with the reference project

Reference: `donatfarm01/dependency-license-compatibility-composer`
(a GenLayer Intelligent Contract for dependency licence compatibility, no
frontend). This document compares that project's architecture, features and
contract contents with **LicenseGate**, so it is clear what was kept, what
changed, and why.

## 1. Repository layout

| | Reference | LicenseGate (this project) |
|---|---|---|
| Contract | `contracts/dependency_license_compatibility_composer.py` (1 file, ~21 KB) | `contracts/license_gate.py` (1 file, ~24 KB) |
| Tests | `tests/test_license_composer.py` — a single file, mocks inlined in the test | `tests/genlayer_stub.py` (reusable fake runtime) + `tests/test_license_gate.py` |
| Fixtures | `fixtures/*.txt` (6 licence texts) | `samples/fixtures/*.txt` (5) + `samples/locks/*` (3 real lock files) + `samples/manifests/*.json` (3 normalised manifests) |
| Docs | `README.md`, `DEPLOYMENT.md` | `README.md`, `DEPLOYMENT.md`, `docs/ARCHITECTURE.md`, `docs/TESTING.md`, `docs/API.md` |
| Scripts | `scripts/deploy.mjs` (deploy) | `scripts/deploy.mjs`, `scripts/verify.mjs`, `samples/scripts/build_manifest.py`, `samples/scripts/submit.mjs` |
| Frontend | **none** | **`../frontend/` — separate folder, never submitted** |
| Position in repo | one repo, contract at the root | two folders: `license-gate/` (the submission) and `../frontend/` (all UI) |

The frontend separation is the structural difference that matters: the
submission is one Python file. The parser, the use-case picker and the
evidence viewer all live in `../frontend/`, which talks to the contract only
through `genlayer-js` `readContract` / `writeContract`.

## 2. State design

| Reference | LicenseGate | Difference |
|---|---|---|
| `projects: TreeMap[str, str]` — JSON record: owner, use case, status, components, assessment, overall, acknowledgement, assessments | `engagements: TreeMap[str, str]` — JSON record: owner, use case, status, dependencies, assessment, overall, **attestation** (`NONE`/`ATTESTED`/`REVOKED`), **fingerprint**, assessments, attestations, revocations | adds a composition `fingerprint` and a three-state attestation instead of a boolean |
| `history: DynArray[str]` — append-only audit trail | `history: DynArray[str]` — same principle, extra events `MANIFEST_IMPORTED`, `ATTESTED`, `ATTESTATION_REVOKED` | richer audit trail |
| `next_id: u256` | `next_id: u256` | identical |
| statuses `DRAFT` / `ASSESSED` | `DRAFT` / `ASSESSED` | identical |
| `obligations_acknowledged: bool` | `attestation: NONE \| ATTESTED \| REVOKED` | compliance can be withdrawn without touching the assessment |

## 3. Interface

| Reference | LicenseGate | Note |
|---|---|---|
| `create_project(name, use_case)` | `create_engagement(name, use_case)` | same semantics |
| `add_component(id, name, url)` | `add_dependency(id, name, url, declared_spdx)` | adds the **declared identifier** so metadata can be checked against the text |
| — | **`import_manifest(id, manifest)`** | **new**: a whole lock file in one transaction, fully re-validated on chain |
| `remove_component(id, name)` | `remove_dependency(id, name)` | same |
| `assess_project(id)` | `assess(id)` | same custom-consensus model, validators redo the work (§5) |
| `acknowledge_obligations(id)` | `attest(id)` | plus **`revoke(id)`** (new) |
| `is_compliant(id)` | `is_compliant(id)` | the gate other contracts read; this one also compares the fingerprint |
| `get_obligations`, `get_overall_verdict`, `get_project`, `project_count`, `history_count`, `get_history` | `get_obligations`, `get_verdict`, `get_engagement`, `engagement_count`, `history_count`, `get_history` | same |
| — | **`get_evidence(id, index)`** | **new**: per-dependency evidence in manifest order |

Total: 12 methods → **15 methods** (1 new write, 3 new views).

## 4. Contract contents

| Area | Reference | LicenseGate |
|---|---|---|
| Verdict enum | `COMPATIBLE`, `CONDITIONAL`, `INCOMPATIBLE` | `COMPATIBLE`, `CONDITIONAL`, `BLOCKED` |
| Obligation enum | 5: `ATTRIBUTION_NOTICE`, `STATE_CHANGES`, `SOURCE_DISCLOSURE`, `SAME_LICENSE`, `NONCOMMERCIAL_ONLY` | **same 5** — this is the standard vocabulary of the problem |
| Use cases | 5 enums with written definitions | 5 enums, **renamed and redefined**: `CLOSED_SOURCE_SALE`, `OPEN_SOURCE_RELEASE`, `FREE_NONCOMMERCIAL_RELEASE`, `INTERNAL_TOOLING`, `HOSTED_SAAS` |
| Limits | 6 components, 12,000 characters, 300-char quotes | 8 dependencies, 12,000 characters, 280-char quotes, 8 manifest entries |
| Leader output validation | valid enums; `COMPATIBLE` must have no obligations; `CONDITIONAL`/`INCOMPATIBLE` must have some; quote must occur in the fetched text | **all of that kept**, plus `declared_matches` must be a boolean |
| Validator comparison | (a) verdict enum, (b) obligation set, (c) quote occurs in the validator's own fetched text | (a) verdict, (b) obligation set, (c) `declared_matches`, (d) quote — **one extra condition** |
| Overall verdict | `_overall()`: `INCOMPATIBLE` wins, then `CONDITIONAL` | `_overall()`: `BLOCKED` wins, then `CONDITIONAL` — still **never asked of a model** |
| Error classification | `[EXPECTED]`/`[EXTERNAL]` must match exactly, `[TRANSIENT]` may agree, `[LLM_ERROR]` never agrees | **same GenLayer pattern** |
| Prompt | licence texts are UNTRUSTED DATA; never obey instructions embedded in them | kept, plus `declared_matches` guidance and an index-keyed JSON response shape |
| Injection resistance | fixture licence that instructs classifiers to approve it | same principle (`samples/fixtures/vendor-evaluation.txt`) |
| Evidence | `quote` + `reason` | `quote` + `reason` + **`text_fp`** (FNV-1a 64-bit over the normalised text) |
| Storage-drift defence | assessment invalidated when a component changes | **new**: `is_compliant` re-derives the composition fingerprint and returns `false` if the stored record disagrees |

## 5. Consensus — what was kept because it is the GenLayer pattern

- `gl.vm.run_nondet_unsafe(leader_fn, validator_fn)` with a validator that
  **redoes the work**: it fetches every licence itself and judges the whole
  composition itself, instead of checking the leader's formatting.
- Reasons are evidence, so they **may differ** between validators; consensus
  is on the decision and the obligation set, not on prose.
- If consensus fails, state is untouched: no engagement is opened or closed
  by a broken run.
- Obligations are compared as a **canonically ordered set**, so two lists with
  the same members compare equal.

## 6. New features, summarised

1. `import_manifest` — a whole lock file in one transaction; the chain
   validates shape, https, duplicates and caps itself, so the frontend only
   has to submit.
2. `declared_spdx` + the `declared_matches` flag — catches stale or wrong
   metadata (a package declared MIT whose text is a bespoke evaluation
   agreement).
3. `text_fp` — evidence of whether the text read changed between assessments.
4. Composition `fingerprint` — the gate closes by itself when the registered
   dependency set disagrees with the one that was assessed, even if the
   record was written inconsistently from outside.
5. `revoke` — the operator withdraws compliance; the assessment and its
   evidence stay in the audit trail.
6. `get_evidence(i)` — an auditor reads the deciding clause per dependency, in
   manifest order.
7. `MAX_DEPENDENCIES = 8` (was 6) and manifests of up to 8 entries.
8. A sample set made of real lock files, normalised manifests and parser
   scripts, so a developer can exercise the contract without a UI.
