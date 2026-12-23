// Read-only health check for a deployed LicenseGate contract.
//
//   node license-gate/scripts/verify.mjs 0xA5eC2a14E1D3114a93cf9c08dA8592f533A5D27C
//
// Uses view calls only: no key, no signature, no fee. Exits non-zero if any
// value differs from what a freshly deployed contract must report.
import { createClient } from "genlayer-js";
import { studionet } from "genlayer-js/chains";

const address = process.argv[2];
if (!address || !/^0x[0-9a-fA-F]{40}$/.test(address)) {
  console.error("usage: node license-gate/scripts/verify.mjs <contract-address>");
  process.exit(2);
}

const client = createClient({ chain: studionet });
const read = (functionName, args = []) =>
  client.readContract({ address, functionName, args });

// Fresh-contract expectations. Engagement "0" does not exist yet, so every
// read must degrade to an empty value instead of raising.
const checks = [
  ["engagement_count", [], "0"],
  ["history_count", [], "0"],
  ["get_engagement", ["0"], ""],
  ["get_verdict", ["0"], ""],
  ["get_obligations", ["0"], "[]"],
  ["get_evidence", ["0", "0"], ""],
  ["is_compliant", ["0"], false],
];

console.log(`verifying ${address} on studionet (chain 61999)\n`);

let healthy = true;
for (const [functionName, args, expected] of checks) {
  const label = `${functionName}(${args.map((a) => JSON.stringify(a)).join(", ")})`;
  try {
    const value = await read(functionName, args);
    const pass = value === expected;
    healthy &&= pass;
    console.log(
      `${pass ? "OK  " : "FAIL"} ${label} = ${JSON.stringify(value)}` +
        (pass ? "" : `   (expected ${JSON.stringify(expected)})`),
    );
  } catch (error) {
    healthy = false;
    console.log(`FAIL ${label} threw: ${error?.message ?? error}`);
  }
}

console.log(
  healthy
    ? `\nhealthy: ${address} answers as a fresh LicenseGate contract`
    : `\nverification failed for ${address} — wrong address, wrong chain, or wrong contract`,
);
process.exit(healthy ? 0 : 1);
