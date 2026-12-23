# Deployment — GenLayer Studionet

| | |
|---|---|
| **Network** | GenLayer Studionet (hosted development network) |
| **Chain ID** | `61999` |
| **Contract** | [`0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C`](https://explorer-studio.genlayer.com/address/0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C) |
| **Explorer** | https://explorer-studio.genlayer.com/address/0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C |
| **Studio import** | https://studio.genlayer.com/?import-contract=0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C |
| **Source** | `contracts/license_gate.py` — one file, submitted byte-for-byte as deployed |
| **Cost** | Studionet is a free testnet. Never use real GEN. |

Everything below is read-only unless stated otherwise; reads need no key and
no fee.

## 1. Reproduce the deployment

```bash
npm install genlayer-js
GENLAYER_PRIVATE_KEY=0x... node license-gate/scripts/deploy.mjs
```

The script prints the schema methods, the deploy transaction, the contract
address, and both links above. Without `GENLAYER_PRIVATE_KEY` it generates a
throwaway account — fine on Studionet, useless for the next run because the
address changes.

To point at the **already deployed** contract instead of deploying again, skip
this section and use section 2.

## 2. Verify the live contract

```bash
node license-gate/scripts/verify.mjs 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C
```

`verify.mjs` performs only `view` calls and must report:

| Call | Expected on a fresh contract |
|---|---|
| `engagement_count()` | `"0"` |
| `history_count()` | `"0"` |
| `get_engagement("0")` | `""` (empty string, not an error) |
| `get_verdict("0")` | `""` |
| `get_obligations("0")` | `"[]"` |
| `is_compliant("0")` | `false` |

Any other value means the address, the chain, or the RPC is wrong.

### Recorded result

Run from this repository against the address above:

```text
verifying 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C on studionet (chain 61999)

OK   engagement_count() = "0"
OK   history_count() = "0"
OK   get_engagement("0") = ""
OK   get_verdict("0") = ""
OK   get_obligations("0") = "[]"
OK   get_evidence("0", "0") = ""
OK   is_compliant("0") = false

healthy: 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C answers as a fresh LicenseGate contract
```

Seven view methods answered, including `get_evidence`, which exists only in
this design — so the address serves this contract and not another one.

## 3. Smoke test on the live contract

Needs a funded Studionet account (test GEN only):

```bash
# full loop: create_engagement -> import_manifest -> assess -> attest -> is_compliant
GENLAYER_PRIVATE_KEY=0x... USE_CASE=CLOSED_SOURCE_SALE \
  node license-gate/samples/scripts/submit.mjs \
  0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C \
  license-gate/samples/manifests/composer.manifest.json
```

Expected transcript:

1. `create_engagement` → engagement `0`, status `DRAFT`;
2. `import_manifest` → `"6"` dependencies (the composer sample, minus any
   entry whose SPDX has no URL mapping);
3. `assess` → `overall: CONDITIONAL` — permissive packages land
   `CONDITIONAL` with `ATTRIBUTION_NOTICE`, the bespoke evaluation licence
   lands `BLOCKED` with `NONCOMMERCIAL_ONLY`;
4. `attest` → allowed only because the overall verdict is `CONDITIONAL`;
5. `is_compliant` → `true`;
6. adding a dependency afterwards → assessment invalidated, `is_compliant`
   flips back to `false` until a fresh `assess` + `attest`.

Every transaction waits for `FINALIZED` and is only reported as successful
when execution is `FINISHED_WITH_RETURN`.

## 4. Frontend against this address

```bash
npx serve frontend
open "http://localhost:3000/?contract=0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C"
```

The client defaults to this address when the query parameter is absent. It
uses read-only calls without a wallet; writes ask for a Studionet account and
estimate fees before signing.

## 5. What is *not* recorded here

- **Transaction hashes and the deployer account** are deliberately not
  transcribed: copy them from the explorer links above if you need an audit
  trail, rather than trusting a number typed into a document.
- **Consensus results are not claimed here.** A live `assess` is evidence
  about the network and the model at that moment; the deterministic evidence
  in this repository is the 31 offline tests in `tests/`.
