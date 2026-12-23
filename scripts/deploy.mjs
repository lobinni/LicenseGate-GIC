// Deploy contracts/license_gate.py to GenLayer Studionet (chain 61999).
//
//   GENLAYER_PRIVATE_KEY=0x... node license-gate/scripts/deploy.mjs
//
// Without a key the script generates a throwaway account — Studionet is a
// free testnet, never use real GEN. This is the only step that needs the
// network; every test in ../tests runs offline.
//
// After a successful run, update DEPLOYMENT.md with the new address.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createClient, createAccount, generatePrivateKey, isSuccessful } from "genlayer-js";
import { studionet } from "genlayer-js/chains";

const here = fileURLToPath(new URL(".", import.meta.url));
const codePath = new URL("../contracts/license_gate.py", import.meta.url);

const account = createAccount(process.env.GENLAYER_PRIVATE_KEY || generatePrivateKey());
const client = createClient({ chain: studionet, account });
const code = new Uint8Array(readFileSync(codePath));

console.log("deployer ", account.address);
console.log("source    contracts/license_gate.py");
console.log(
  "schema    ",
  Object.keys((await client.getContractSchemaForCode(code)).methods).join(", "),
);

// Current Studionet requires fee fields; Studio credits any shortfall, so this
// stays free testnet GEN, never real funds.
const estimate = await client.estimateTransactionFees();
const fees = { distribution: estimate.distribution, feeValue: estimate.feeValue };

const hash = await client.deployContract({ code, args: [], fees });
console.log("deploy tx ", hash);

const tx = await client.waitForFinalization({ hash });
if (!isSuccessful(tx)) {
  throw new Error(`deploy failed: ${tx.statusName} / ${tx.txExecutionResultName}`);
}

const address = tx.txDataDecoded?.contractAddress ?? tx.recipient;
console.log("contract  ", address);
console.log("studio    ", `https://studio.genlayer.com/?import-contract=${address}`);
console.log("explorer  ", `https://explorer-studio.genlayer.com/address/${address}`);
console.log("");
console.log("next steps:");
console.log(`  node ${here}verify.mjs ${address}`);
console.log(
  `  GENLAYER_PRIVATE_KEY=0x... node ${here}../samples/scripts/submit.mjs ${address} ../samples/manifests/composer.manifest.json`,
);
console.log("  then update DEPLOYMENT.md and README.md with the new address");
