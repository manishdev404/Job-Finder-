// The sheet script's row logic (decide() in docs/sheet-sync.gs), tried
// without a sheet. Run by tests/test_sheet.py, or: node tests/sheet_sync_check.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "docs", "sheet-sync.gs"), "utf8"), ctx);
// plain copies: objects made inside the sandbox fail a strict deep-equal
const decide = (...args) => JSON.parse(JSON.stringify(ctx.decide(...args)));

const DRAFT = "H Draft", SAPNA = "Sapna need to apply", APPLIED = "B Application Submitted";
const OVER = ["", DRAFT, SAPNA];                       // what sheet.py sends with a draft
const URL = "https://acme.com/jobs/1";
const job = (status, extra = {}) => ({
  company: "Acme", title: "SDE 1", role: "SDE 1", url: URL, notes: "ATS 80%",
  status, ...(status === APPLIED ? {} : { over: OVER }), ...extra,
});
const row = (status, remark = "x") => ["Acme", "SDE 1", status, URL, "01/12/2026", remark];
const DAY = "2026-12-17";
const other = ["Beta", "Dev", APPLIED, "https://beta.com/1", "", ""];

// not in the tab: a new row with the status sent, dated today
let d = decide([other], job(DRAFT), DAY);
assert.strictEqual(d.action, "added");
assert.deepStrictEqual(d.values, ["Acme", "SDE 1", DRAFT, URL, DAY, "ATS 80%"]);
assert.strictEqual(decide([], job(SAPNA), DAY).values[2], SAPNA);

// draft -> Sapna and back: the same row (row 3: the second data row), status and date move
d = decide([other, row(DRAFT)], job(SAPNA), DAY);
assert.deepStrictEqual([d.action, d.row, d.was, d.set], ["updated", 3, DRAFT, { 3: SAPNA, 5: DAY }]);
d = decide([other, row(SAPNA)], job(DRAFT), DAY);
assert.deepStrictEqual([d.action, d.set], ["updated", { 3: DRAFT, 5: DAY }]);

// either draft -> applied: same row
for (const was of [DRAFT, SAPNA]) {
  d = decide([row(was)], job(APPLIED, { date: "2026-12-18" }), "2026-12-18");
  assert.deepStrictEqual([d.action, d.row, d.set], ["updated", 2, { 3: APPLIED, 5: "2026-12-18" }]);
}

// a row past the drafts is never moved back to one
for (const was of [APPLIED, "A Refrral ", "D Rejected", "Interview Scheduled"]) {
  d = decide([row(was)], job(DRAFT), DAY);
  assert.deepStrictEqual([d.action, d.row, d.was, d.set], ["kept", 2, was.trim(), undefined], was);
}

// a row typed by hand with no status takes the draft
assert.deepStrictEqual(decide([row("")], job(SAPNA), DAY).set, { 3: SAPNA, 5: DAY });

// the same status again: nothing written
assert.strictEqual(decide([row(DRAFT)], job(DRAFT), DAY).action, "already");
assert.strictEqual(decide([row("b application submitted")], job(APPLIED), DAY).action, "already");

// a blank remark gets Job Radar's, alongside the status
assert.deepStrictEqual(decide([row(DRAFT, "")], job(SAPNA), DAY).set, { 3: SAPNA, 5: DAY, 6: "ATS 80%" });

// the posting under another link, found by its job ID
d = decide([["Acme", "SDE 1", DRAFT, "https://acme.wd3.myworkdayjobs.com/en-US/x/job/SDE_R0138600", "", "x"]],
           job(SAPNA, { url: "https://acme.wd3.myworkdayjobs.com/x/job/Blr/SDE_R0138600", ref: "R0138600" }), DAY);
assert.strictEqual(d.action, "updated");

// an older Job Radar (no status, no over): applied, as before
d = decide([row(DRAFT)], { company: "Acme", title: "SDE 1", url: URL }, DAY);
assert.deepStrictEqual(d.set, { 3: APPLIED, 5: DAY });
assert.strictEqual(decide([row(APPLIED)], { company: "Acme", title: "SDE 1", url: URL }, DAY).action, "already");

console.log("sheet script tests PASS");
