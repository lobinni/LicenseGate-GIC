#!/usr/bin/env python3
"""Parse a real dependency lock file into the manifest LicenseGate imports.

The frontend does exactly this in the browser; this script is the
command-line twin, so a contract developer can test `import_manifest`
without a UI.

Usage:
    python3 samples/scripts/build_manifest.py composer.lock
    python3 samples/scripts/build_manifest.py package-lock.json
    python3 samples/scripts/build_manifest.py requirements.txt

Output (stdout) is the JSON string passed to import_manifest(). It carries
only what the chain needs: name, licence URL, declared SPDX identifier.
Versions are kept for the operator's eyes and ignored by the contract.
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Where each ecosystem publishes its licence text. One place to update when a
# vendor moves; the contract only ever sees the resulting https URL.
LICENSE_URLS = {
    "MIT": "https://opensource.org/license/mit",
    "Apache-2.0": "https://www.apache.org/licenses/LICENSE-2.0",
    "BSD-2-Clause": "https://opensource.org/license/bsd-2-clause",
    "BSD-3-Clause": "https://opensource.org/license/bsd-3-clause",
    "GPL-3.0-only": "https://www.gnu.org/licenses/gpl-3.0.txt",
    "GPL-3.0-or-later": "https://www.gnu.org/licenses/gpl-3.0.txt",
    "LGPL-3.0-only": "https://www.gnu.org/licenses/lgpl-3.0.txt",
    "AGPL-3.0-only": "https://www.gnu.org/licenses/agpl-3.0.txt",
    "MPL-2.0": "https://www.mozilla.org/en-US/MPL/2.0/",
    "ISC": "https://opensource.org/license/isc-license-txt",
    "Unlicense": "https://unlicense.org/Unlicense.txt",
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/legalcode.txt",
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/legalcode.txt",
    "CC-BY-NC-4.0": "https://creativecommons.org/licenses/by-nc/4.0/legalcode.txt",
    "0BSD": "https://opensource.org/license/0bsd",
    "PSF-2.0": "https://docs.python.org/3/license.html",
    "Zlib": "https://opensource.org/license/zlib",
}

MAX_ENTRIES = 8  # mirrors MAX_DEPENDENCIES in contracts/license_gate.py


def url_for(spdx: str) -> str | None:
    """None means "cannot be mapped from metadata alone" — the operator must
    register that dependency's licence text URL by hand."""
    if not spdx or spdx == "NOASSERTION":
        print(
            "warning: NOASSERTION for a dependency — skipped, register its "
            "licence text URL by hand",
            file=sys.stderr,
        )
        return None
    if spdx not in LICENSE_URLS:
        print(
            "warning: no licence URL mapping for %r — skipped; add it to "
            "LICENSE_URLS" % spdx,
            file=sys.stderr,
        )
        return None
    return LICENSE_URLS[spdx]


def entry(name: str, version: str, spdx: str) -> dict | None:
    url = url_for(spdx)
    if url is None:
        return None
    return {
        "name": name,
        "version": version,
        "license_url": url,
        "declared_spdx": spdx,
    }


def from_composer_lock(data: dict) -> list[dict]:
    out = []
    sections = [s for s in ("packages", "packages-dev") if data.get(s)]
    if not sections:
        sections = ["dependencies"]  # already-normalised manifest shape
    for section in sections:
        for pkg in data.get(section, []):
            licence = pkg.get("license") or ["NOASSERTION"]
            if isinstance(licence, str):
                licence = [licence]
            out.append(entry(pkg["name"], pkg.get("version", ""), licence[0]))
    return out


def from_package_lock(data: dict) -> list[dict]:
    out = []
    packages = data.get("packages") or {
        k: v for k, v in data.get("dependencies", {}).items()
    }
    for path, pkg in packages.items():
        if path == "":
            continue  # the root project itself
        name = path.split("node_modules/")[-1]
        licence = pkg.get("license") or "NOASSERTION"
        if isinstance(licence, dict):
            licence = licence.get("type", "NOASSERTION")
        out.append(entry(name, pkg.get("version", ""), licence))
    return out


def from_requirements(lines: list[str]) -> list[dict]:
    out = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("#", "-")):
            continue
        name = line.split("==")[0].split(">=")[0].split("[")[0].strip()
        version = ""
        for sep in ("==", ">=", "<=", "~=", "!="):
            if sep in line:
                version = line.split(sep, 1)[1].split(";")[0].strip()
                break
        # PyPI metadata is not in requirements.txt: these are the defaults for
        # the sample set, overridden per package below.
        spdx = SPDX_BY_PACKAGE.get(name.lower(), "NOASSERTION")
        out.append(entry(name, version, spdx))
    return out


SPDX_BY_PACKAGE = {
    "requests": "Apache-2.0",
    "numpy": "BSD-3-Clause",
    "django": "BSD-3-Clause",
    "yt-dlp": "Unlicense",
    "fontawesomefree": "CC-BY-4.0",
    "matplotlib": "PSF-2.0",
    "scrapy": "BSD-3-Clause",
}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    path = argv[1]
    base = os.path.basename(path)
    # The repository's own sample locks win over anything in the cwd, so the
    # documented commands behave the same from every directory.
    if not os.path.isabs(path):
        for folder in ("locks", "manifests"):
            candidate = os.path.join(ROOT, "samples", folder, base)
            if os.path.exists(candidate):
                path = candidate
                break
    if not os.path.exists(path):
        raise SystemExit("no such file: %s" % path)
    with open(path, encoding="utf-8") as handle:
        text = handle.read()

    if base == "composer.lock":
        deps = from_composer_lock(json.loads(text))
        source = "composer.lock"
    elif base == "package-lock.json":
        deps = from_package_lock(json.loads(text))
        source = "package-lock.json"
    elif base.endswith(".txt"):
        deps = from_requirements(text.splitlines())
        source = base
    else:
        print("unsupported input: %s" % base, file=sys.stderr)
        return 2

    deps = [d for d in deps if d]
    if not deps:
        print("no dependencies parsed from %s" % base, file=sys.stderr)
        return 1
    if len(deps) > MAX_ENTRIES:
        print(
            "parsed %d entries; the contract accepts at most %d — assess in "
            "groups" % (len(deps), MAX_ENTRIES),
            file=sys.stderr,
        )
        deps = deps[:MAX_ENTRIES]

    print(json.dumps({"source": source, "dependencies": deps}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
