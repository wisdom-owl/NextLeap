// Runs the tests. VS Code can open the project as "d:\", while Vitest looks for itself
// in "D:\". It would then load twice, and no test would run.
import { spawnSync } from "node:child_process";
import { realpathSync } from "node:fs";

const { status } = spawnSync(
  process.execPath,
  ["node_modules/vitest/vitest.mjs", "run", ...process.argv.slice(2)],
  { cwd: realpathSync.native("."), stdio: "inherit" },
);
process.exit(status ?? 1);
