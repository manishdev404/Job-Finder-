// The online copy's own logic, tried without Supabase or a sheet. Run by
// tests/test_online_status.py with a file of cases:
//   node tests/online_check.js cases.json
// - web/lib/server/sheet.ts must build the same Google Sheet row as
//   jobradar/sheet.py for each case (the file holds sheet.py's answers);
// - web/lib/server/pending.ts lays the statuses set online over synced rows.
// Both .ts files are compiled here with the web app's own TypeScript.
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const web = path.join(__dirname, "..", "web");
const ts = require(path.join(web, "node_modules", "typescript"));

function load(file) {
  const src = fs.readFileSync(path.join(web, file), "utf8");
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const mod = { exports: {} };
  new Function("module", "exports", "require", js)(mod, mod.exports, require);
  return mod.exports;
}

const sheet = load("lib/server/sheet.ts");
const pending = load("lib/server/pending.ts");

// --- the same sheet row as sheet.py ----------------------------------------------------------
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
assert.ok(cases.length >= 4, "cases from test_online_status.py");
for (const { app, job, mine, status, want } of cases) {
  const got = sheet.entry(app, job, mine, status);
  assert.deepStrictEqual(got, want, `${app.company}: sheet.ts and sheet.py differ`);
}

// --- statuses set online, over the synced rows -------------------------------------------------
const T = 1790000000;
const ch = (id, at, status, job_id = null, app_id = null) => ({ id, job_id, app_id, status, at });
const app = { id: 7, job_id: "j1", status: "referral_asked", updated_at: T };

// nothing set online: the synced status
assert.strictEqual(pending.statusNow([], app, "j1"), "referral_asked");
assert.strictEqual(pending.statusNow([], null, "j9"), null);
// set online after the sync, on the job or on its History row: the newest wins
const changes = [ch(1, T + 10, "sheet_draft", "j1"), ch(2, T + 20, "sheet_sapna", null, 7)];
assert.strictEqual(pending.statusNow(changes, app, "j1"), "sheet_sapna");
// older than the synced row (the laptop changed it since): the synced one stands
assert.strictEqual(pending.statusNow([ch(3, T - 5, "applied", "j1")], app, "j1"), "referral_asked");
// a job with no history yet
assert.strictEqual(pending.statusNow([ch(4, T, "applied", "j9")], null, "j9"), "applied");
assert.strictEqual(pending.statusNow([ch(4, T, "applied", "j9")], null, "j8"), null);

// History: the row moves, its events grow, applied dates it; a job set online
// with no row yet comes back for the caller to make one
const rows = [{ ...app, applied_at: null, events: [{ status: "referral_asked", at: T }] },
              { id: 8, job_id: null, status: "sheet_draft", updated_at: T, applied_at: null, events: [] }];
const { apps, newJobs } = pending.overlayApplications(rows, [
  ...changes, ch(5, T + 30, "applied", "j1"), ch(6, T + 5, "applied", null, 8),
  ch(7, T + 40, "sheet_draft", "j9"), ch(8, T + 50, "applied", "j9"),
]);
assert.strictEqual(apps[0].status, "applied");
assert.strictEqual(apps[0].updated_at, T + 30);
assert.strictEqual(apps[0].applied_at, T + 30);
assert.deepStrictEqual(apps[0].events.map((e) => e.status),
  ["referral_asked", "sheet_draft", "sheet_sapna", "applied"]);
assert.strictEqual(apps[1].status, "applied", "a hand-added row, by its id");
assert.strictEqual(rows[0].status, "referral_asked", "the synced rows are not changed in place");
assert.deepStrictEqual(newJobs.map((l) => l.map((c) => c.id)), [[7, 8]]);

console.log("online copy tests PASS");
