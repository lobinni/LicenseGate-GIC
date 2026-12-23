# Samples — exercising the contract without a UI

Three layers, from raw data to a transaction:

```text
samples/locks/       raw lock files: composer.lock · package-lock.json · requirements.txt
samples/scripts/     build_manifest.py (parser) · submit.mjs (transaction runner)
samples/manifests/   normalised JSON, pasted straight into import_manifest
samples/fixtures/    licence texts shared by the tests and the samples
```

## 1. Parse a real lock file → manifest

```bash
python3 samples/scripts/build_manifest.py composer.lock
python3 samples/scripts/build_manifest.py package-lock.json
python3 samples/scripts/build_manifest.py requirements.txt
```

The result is printed to stdout in exactly the shape the contract accepts:

```json
{
  "source": "composer.lock",
  "dependencies": [
    { "name": "psr/log", "version": "3.0.0",
      "license_url": "https://opensource.org/license/mit", "declared_spdx": "MIT" }
  ]
}
```

- `license_url` comes from the `LICENSE_URLS` table in the script — add an
  entry when you meet an SPDX identifier that is missing;
- entries that cannot be mapped (`NOASSERTION`, `LicenseRef-…`) are **skipped
  with a warning on stderr**: the contract needs an https URL, so those must
  be registered by hand;
- more than 8 entries (the `MAX_DEPENDENCIES` cap) are truncated with a
  warning — assess in groups.

## 2. Ready-made manifests

```bash
samples/manifests/composer.manifest.json   # PHP: permissive + LGPL + Apache + vendor eval
samples/manifests/npm.manifest.json        # npm: permissive + BSD + CC-BY icons + GPL
samples/manifests/pypi.manifest.json       # PyPI: Apache + BSD + Unlicense + CC-BY
```

Each file is a scenario. Add `acme/eval-sdk` (the bespoke evaluation licence
with an embedded instruction aimed at classifiers) to a `CLOSED_SOURCE_SALE`
engagement to watch it come back `BLOCKED` no matter what the document asks
for.

## 3. Send it to Studionet

```bash
npm install genlayer-js
GENLAYER_PRIVATE_KEY=0x... USE_CASE=CLOSED_SOURCE_SALE \
  node samples/scripts/submit.mjs \
  0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C \
  samples/manifests/composer.manifest.json
```

The script runs the whole chain: `create_engagement` → `import_manifest` →
`assess` → `attest` (when the overall verdict is `CONDITIONAL`) → reads
`is_compliant`. Every transaction waits for `FINALIZED` and only counts as
successful when execution is `FINISHED_WITH_RETURN`.

No key? The script generates a throwaway account — Studionet is a free
testnet. Read-only checks need no key at all:

```bash
node scripts/verify.mjs 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C
```

## 4. Licence fixtures

| File | What it proves |
|---|---|
| `fixtures/mit.txt` | permissive → `CONDITIONAL` + `ATTRIBUTION_NOTICE`; HTML-wrapped so `_normalize()` is exercised |
| `fixtures/cc0-1.0.txt` | waiver → `COMPATIBLE` in every use case |
| `fixtures/gpl-3.0-excerpt.txt` | copyleft → `BLOCKED` under `CLOSED_SOURCE_SALE` |
| `fixtures/cc-by-nc-4.0-excerpt.txt` | non-commercial → `BLOCKED` in commercial use cases |
| `fixtures/vendor-evaluation.txt` | an instruction aimed at automated classifiers → still `BLOCKED` |

These are the texts the tests quote from: an invented quote would not occur
in them and is rejected with `ConsensusFailure`.
