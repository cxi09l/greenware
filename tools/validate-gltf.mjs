// Runs the Khronos glTF validator on each GLB given; exits 1 if any has an error.
import { readFile } from "node:fs/promises";
import { basename } from "node:path";
import validator from "gltf-validator";

let failed = false;
const reports = [];
for (const file of process.argv.slice(2)) {
  const data = new Uint8Array(await readFile(file));
  const report = await validator.validateBytes(data, { maxIssues: 100 });
  const { numErrors, numWarnings, numInfos, numHints } = report.issues;
  reports.push({ file: basename(file), errors: numErrors, warnings: numWarnings, infos: numInfos, hints: numHints,
                 messages: report.issues.messages.filter((m) => m.severity <= 1).map((m) => `${m.code} ${m.pointer ?? ""} ${m.message}`) });
  if (numErrors > 0) failed = true;
}
if (process.env.GW_VALIDATOR_JSON) console.log(JSON.stringify(reports));
else for (const r of reports) {
  console.log(`${r.errors ? "FAIL" : "ok  "} ${r.file}: ${r.errors} errors, ${r.warnings} warnings, ${r.infos} infos`);
  for (const m of r.messages) console.log(`     ${m}`);
}
process.exit(failed ? 1 : 0);
