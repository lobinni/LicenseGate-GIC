// Submit an assessment to LicenseGate on GenLayer Studionet (chain 61999).
//
//   GENLAYER_PRIVATE_KEY=0x... node samples/scripts/submit.mjs <contract> <manifest.json>
//
// This script is the "contract only" submission path: it reads the normalised
// manifest produced by samples/scripts/build_manifest.py and talks to the
// deployed contract. No frontend code, no parser, no UI ships with it — the
// frontend lives separately in /frontend and is never part of a contract
// submission.
import { readFileSync } from "node:fs";
import { createClient, createAccount, generatePrivateKey, isSuccessful } from "genlayer-js";
import { studionet } from "genlayer-js/chains";

const [address, manifestPath] = process.argv.slice(2);
if (!address || !manifestPath) {
  console.error("usage: GENLAYER_PRIVATE_KEY=0x... node samples/scripts/submit.mjs <contract> <manifest.json>");
  process.exit(2);
}

const account = createAccount(process.env.GENLAYER_PRIVATE_KEY || generatePrivateKey());
const client = createClient({ chain: studionet, account });
const manifest = JSON.stringify(JSON.parse(readFileSync(manifestPath, "utf8")));
const useCase = process.env.USE_CASE || "CLOSED_SOURCE_SALE";
const name = process.env.PROJECT_NAME || "Sample engagement";

async function write(functionName, args) {
  const estimate = await client.estimateTransactionFeesForWrite({ address, functionName, args });
  const hash = await client.writeContract({
    address,
    functionName,
    args,
    fees: {
      distribution: estimate.distribution,
      feeValue: estimate.feeValue,
      ...(estimate.messageAllocations ? { messageAllocations: estimate.messageAllocations } : {}),
    },
  });
  const receipt = await client.waitForFinalization({ hash });
  if (!isSuccessful(receipt)) {
    throw new Error(`${functionName} failed: ${receipt.statusName} / ${receipt.txExecutionResultName}`);
  }
  console.log(`${functionName} → ${hash}`);
  return receipt;
}

const created = await write("create_engagement", [name, useCase]);
const engagementId = await client.readContract({
  address,
  functionName: "engagement_count",
  args: [],
  transactionHashVariant: "LATEST_FINAL",
});
const id = String(BigInt(engagementId) - 1n);
console.log("engagement", id);

await write("import_manifest", [id, manifest]);
const assessmentRaw = await write("assess", [id]);
const verdict = await client.readContract({
  address,
  functionName: "get_verdict",
  args: [id],
  transactionHashVariant: "LATEST_FINAL",
});
console.log("overall verdict:", verdict);

if (verdict === "CONDITIONAL") {
  await write("attest", [id]);
}
const compliant = await client.readContract({
  address,
  functionName: "is_compliant",
  args: [id],
  transactionHashVariant: "LATEST_FINAL",
});
console.log("is_compliant:", compliant);
console.log(`explorer: https://explorer-studio.genlayer.com/address/${address}`);
void created;
void assessmentRaw;
