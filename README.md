# LicenseGate — GenLayer Intelligent Contract

**A single contract answers the question a dependency list cannot: may these
components be shipped together, in this specific way — and if so, what do we
have to do?**

This folder is the **whole submission**. It is a pure Intelligent Contract
project: there is no frontend here, and nothing here depends on one. The UI
lives in `../frontend/` and only ever calls `readContract` / `writeContract`.

> **Not legal advice.** This is a consensus-backed reading of licence texts,
> with the deciding clause quoted for every verdict. It is a screening and
> audit primitive, not a substitute for counsel, and no verdict here creates
> or removes a legal obligation.

**Deployed:** GenLayer Studionet, chain `61999` —
[`0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C`](https://explorer-studio.genlayer.com/address/0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C)
(see [DEPLOYMENT.md](DEPLOYMENT.md)).

## Folder layout

```text
license-gate/
├── contracts/license_gate.py       # the only file submitted to GenLayer
├── tests/genlayer_stub.py          # fake runtime (GenVM, web, LLM) for tests
├── tests/test_license_gate.py      # 31 tests, standard library only
├── samples/fixtures/*.txt          # licence texts shared by tests and samples
├── samples/locks/*                 # composer.lock · package-lock.json · requirements.txt
├── samples/manifests/*.json        # normalised manifests, ready for import_manifest
├── samples/scripts/build_manifest.py   # lock file -> manifest (off-chain parser)
├── samples/scripts/submit.mjs      # create -> import -> assess -> attest via CLI
├── scripts/deploy.mjs              # deploy to Studionet
├── scripts/verify.mjs              # read-only health check of a live address
├── DEPLOYMENT.md                   # live address, verification, smoke test
├── README.md · docs/ARCHITECTURE.md · docs/TESTING.md · docs/API.md
```

## Quick start

```bash
# 1. Tests — no network, no API key, no GenVM
cd license-gate
python3 -m unittest discover -s tests -v          # Ran 31 tests ... OK

# 2. Build a manifest from a real lock file
python3 samples/scripts/build_manifest.py composer.lock > /tmp/manifest.json

# 3. Check the deployed contract (read-only)
node scripts/verify.mjs 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C

# 4. Run a full assessment against it (needs a Studionet account)
GENLAYER_PRIVATE_KEY=0x... node samples/scripts/submit.mjs \
  0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C samples/manifests/composer.manifest.json
```

## What the contract does

1. **Open an engagement** pinned to one defined use case
   (`create_engagement`). A use case is an enum with a fixed definition, not
   free text — five of them: `CLOSED_SOURCE_SALE`, `OPEN_SOURCE_RELEASE`,
   `FREE_NONCOMMERCIAL_RELEASE`, `INTERNAL_TOOLING`, `HOSTED_SAAS`.
2. **Import a manifest** (`import_manifest`) — one transaction for a whole
   lock file, validated again on chain (https, duplicates, caps).
3. **Assess** (`assess`, callable by anyone): every licence is fetched live
   and the whole composition is judged at once. Each dependency gets exactly
   one verdict (`COMPATIBLE` / `CONDITIONAL` / `BLOCKED`), a fixed-enum
   obligation list, a verbatim deciding clause, a reason, and a fingerprint
   of the text that was read.
4. **Compose deterministically** — `_overall()` is plain code: one `BLOCKED`
   blocks the work, otherwise any `CONDITIONAL` makes it conditional. The
   model never answers the overall question.
5. **Attest, then gate** — `is_compliant(id)` is true only for a current
   `COMPATIBLE` assessment, or a `CONDITIONAL` one attested by the operator
   and not since revoked, and only while the stored composition fingerprint
   still matches the registered dependencies.

## Interface

```text
create_engagement(name, use_case)            write        anyone
import_manifest(id, manifest)                write        operator
add_dependency(id, name, url, declared_spdx) write        operator
remove_dependency(id, name)                  write        operator
assess(id) -> {overall, assessment}          write        anyone
attest(id)                                   write        operator
revoke(id)                                   write        operator
is_compliant(id) -> bool                     view         the gate
get_obligations(id) / get_verdict(id)        view
get_engagement(id) / get_evidence(id, i)     view
engagement_count() / history_count() / get_history(i)  view
```

Full reference: [docs/API.md](docs/API.md).

## Submission boundary

```text
SUBMIT      license-gate/**   contracts + tests + samples + docs + deploy scripts
DO NOT      frontend/**       client and documentation site, deployed separately
DO NOT      node_modules/ · dist/ · any secret, key or private RPC
```

## Further reading

- [DEPLOYMENT.md](DEPLOYMENT.md) — live address, verification, smoke test
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — architecture, feature-by-feature comparison with the reference project
- [docs/TESTING.md](docs/TESTING.md) — how to run and extend the 31 tests
- [docs/API.md](docs/API.md) — methods, enums, error codes, deployment
- [samples/README.md](samples/README.md) — fixtures, locks, manifests, scripts
