# API and deployment

## 1. Enums

```text
USE_CASES (5, full definitions live in the contract)
  CLOSED_SOURCE_SALE            sold binaries, recipients get no source
  OPEN_SOURCE_RELEASE           sold, but the complete corresponding source is offered
  FREE_NONCOMMERCIAL_RELEASE    given away, non-commercial, source provided
  INTERNAL_TOOLING              used inside one commercial organisation only
  HOSTED_SAAS                   paid service over a network, no copy conveyed

VERDICTS      COMPATIBLE | CONDITIONAL | BLOCKED
OBLIGATIONS   ATTRIBUTION_NOTICE | STATE_CHANGES | SOURCE_DISCLOSURE
              | SAME_LICENSE | NONCOMMERCIAL_ONLY
STATUS        DRAFT | ASSESSED
ATTESTATION   NONE | ATTESTED | REVOKED
```

## 2. Methods

| Method | Kind | Caller | Description |
|---|---|---|---|
| `create_engagement(name, use_case) -> id` | write | anyone | Opens an engagement pinned to one use case. Returns a decimal-string id. |
| `import_manifest(id, manifest) -> count` | write | operator | Imports `{source, dependencies:[{name, license_url, declared_spdx}]}` in **one transaction**. Validates: JSON object, non-empty `dependencies`, ≤ 8 entries, `https://`, no duplicate names, ≤ 8 dependencies total. Returns the number added. |
| `add_dependency(id, name, url, declared_spdx)` | write | operator | Adds one dependency. Nothing is fetched here — the text is read at `assess` time. |
| `remove_dependency(id, name)` | write | operator | Removes one dependency (case-insensitive) and invalidates the assessment. |
| `assess(id) -> {overall, assessment}` | write | **anyone** | Fetches every licence live and judges the composition through custom consensus. |
| `attest(id)` | write | operator | Only for an `ASSESSED` + `CONDITIONAL` engagement that is not already attested. |
| `revoke(id)` | write | operator | Closes the gate; the assessment and evidence are untouched. |
| `is_compliant(id) -> bool` | view | anyone | **The gate.** |
| `get_obligations(id) -> JSON[]` | view | anyone | Union of the current obligations, canonical order. |
| `get_verdict(id) -> str` | view | anyone | `COMPATIBLE` / `CONDITIONAL` / `BLOCKED` / `""`. |
| `get_engagement(id) -> JSON` | view | anyone | The whole record. |
| `get_evidence(id, index) -> JSON` | view | anyone | Evidence for dependency `index` (manifest order): `verdict`, `obligations`, `quote`, `reason`, `declared_matches`, `text_fp`, `declared_spdx`. |
| `engagement_count() / history_count() / get_history(i)` | view | anyone | Counters and the append-only audit trail. |

### When `is_compliant(id)` is `true`

```text
status == ASSESSED
AND fingerprint(record) == fingerprint(current dependencies)
AND attestation != REVOKED
AND ( overall == COMPATIBLE
      OR (overall == CONDITIONAL AND attestation == ATTESTED) )
```

Anything else is `false`: not assessed, changed since assessment, revoked,
`BLOCKED`, or a record whose stored composition disagrees with its own
dependency list.

### Error codes

| Prefix | Meaning | In consensus |
|---|---|---|
| `[EXPECTED]` | invalid input or missing permission | must match **exactly** |
| `[EXTERNAL]` | HTTP 4xx while fetching a licence | must match **exactly** |
| `[TRANSIENT]` | HTTP 5xx | may agree |
| `[LLM_ERROR]` | garbage output, invented quote, unknown enum | **never** agrees → leader rotation |

If consensus fails, state is untouched.

## 3. Deployment

**Live contract — GenLayer Studionet, chain `61999`:**
[`0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C`](https://explorer-studio.genlayer.com/address/0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C)

Studio import: `https://studio.genlayer.com/?import-contract=0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C`
Full notes, verification and smoke test: [../DEPLOYMENT.md](../DEPLOYMENT.md)

```bash
# verify a live address — read-only, no key, no fee
node license-gate/scripts/verify.mjs 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C

# redeploy from source (changes the address — update DEPLOYMENT.md afterwards)
npm install genlayer-js
GENLAYER_PRIVATE_KEY=0x... node license-gate/scripts/deploy.mjs
```

Reads from application code (no key, no fee):

```js
import { createClient } from "genlayer-js";
import { studionet } from "genlayer-js/chains";

const client = createClient({ chain: studionet });
const compliant = await client.readContract({
  address: "0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C",
  functionName: "is_compliant",
  args: ["0"],
});
```

## 4. End-to-end run (no frontend required)

```bash
# 1. manifest from a real lock file
python3 license-gate/samples/scripts/build_manifest.py composer.lock > /tmp/manifest.json

# 2. create + import + assess + attest in one CLI run
GENLAYER_PRIVATE_KEY=0x... USE_CASE=CLOSED_SOURCE_SALE \
  node license-gate/samples/scripts/submit.mjs \
  0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C /tmp/manifest.json
```

The script prints the overall verdict and `is_compliant`, waits for
`FINALIZED` on every transaction, and only reports success when execution is
`FINISHED_WITH_RETURN`.

## 5. Frontend separation — the submission rule

```text
SUBMIT      license-gate/**            contracts + tests + samples + docs + scripts
DO NOT      frontend/**                client and docs site, deployed separately
DO NOT      node_modules/ · dist/ · any secret, key or private RPC
```

`../frontend/` uses exactly two public SDK surfaces:

- **read**: `client.readContract({address, functionName, args, ...})` — no
  wallet, no key, no fee;
- **write**: `client.writeContract({address, functionName, args, fees})` on a
  client created with `provider: window.ethereum`, with
  `estimateTransactionFeesForWrite` before signing.

There is **no import in either direction**: the contract is Python deployed
as code, the client only knows *method names and arguments* (table above).
That is why a submission never needs to carry the UI.
