// Tests for the "Your call" scoring block in site/index.html.
// The block is fenced with /*SCORE-BEGIN*/ ... /*SCORE-END*/ and has no DOM
// dependencies, so it can be lifted out and run here.  Run: node tests/test_site_scoring.mjs
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const html = readFileSync(join(here, "..", "site", "index.html"), "utf8");
const m = /\/\*SCORE-BEGIN\*\/([\s\S]*?)\/\*SCORE-END\*\//.exec(html);
assert.ok(m, "SCORE block not found");
const SCORE = new Function(m[1] + "; return SCORE;")();

const A = [ // three areas: B/H both stated; only H stated; both stated, high power
  { id: "aa", name: "AA", power: 0, fork: { map: { B: 0, H: 1 }, short: ["a0", "a1"] } },
  { id: "bb", name: "BB", power: 1, fork: { map: { B: null, H: 0 }, short: ["b0", "b1"] } },
  { id: "cc", name: "CC", power: 2, fork: { map: { B: 0, H: 1 }, short: ["c0", "c1"] } },
  { id: "dd", name: "DD", power: 0 }, // no fork → not a question
];
let t = 0;
function test(name, fn) { fn(); t++; console.log("  ok  " + name); }

test("no answers → nothing scored, total counts only areas with a fork", () => {
  const r = SCORE.score(A, {});
  assert.equal(r.total, 3); assert.equal(r.answered, 0);
  assert.equal(r.cands.B.pct, null); assert.equal(r.cands.H.pct, null); assert.equal(r.leader, null);
});
test("all-B answers → B 100%, H 0%; unstated cell excluded from n but drawn", () => {
  const r = SCORE.score(A, { aa: { side: 0, w: 2 }, bb: { side: 1, w: 2 }, cc: { side: 0, w: 2 } });
  assert.deepEqual([r.cands.B.k, r.cands.B.n, r.cands.B.pct], [2, 2, 100]);
  assert.deepEqual([r.cands.H.k, r.cands.H.n, r.cands.H.pct], [0, 3, 0]);
  assert.equal(r.rows.find(x => x.id === "bb").B, "unstated");
  assert.equal(r.leader, "B"); assert.deepEqual(r.partWays, []);
});
test("skip excludes the area from both denominators but counts as answered", () => {
  const r = SCORE.score(A, { aa: { side: null, w: 2 }, cc: { side: 1, w: 2 } });
  assert.equal(r.answered, 2);
  assert.equal(r.cands.B.n, 1); assert.equal(r.cands.H.n, 1);
  assert.equal(r.rows.find(x => x.id === "aa").B, "skip");
  assert.equal(r.leader, "H");
});
test("weights: 'a lot' on a disagreement outweighs 'a little' on an agreement", () => {
  const r = SCORE.score(A, { aa: { side: 0, w: 1 }, cc: { side: 1, w: 3 } });
  // B: with on aa (1), against on cc (3) → 25%; H: the mirror → 75%
  assert.equal(r.cands.B.pct, 25); assert.equal(r.cands.H.pct, 75);
  assert.equal(r.leader, "H"); assert.deepEqual(r.partWays, ["aa"]);
});
test("power lens multiplies by 1/2/3 and can flip the leader", () => {
  const ans = { aa: { side: 0, w: 3 }, cc: { side: 1, w: 1 } }; // B leads unweighted 75/25
  const off = SCORE.score(A, ans, { power: false }), on = SCORE.score(A, ans, { power: true });
  assert.equal(off.cands.B.pct, 75);
  // on: aa weight 3×1=3 (with B), cc weight 1×3=3 (against B) → 50/50 → no leader
  assert.equal(on.cands.B.pct, 50); assert.equal(on.cands.H.pct, 50); assert.equal(on.leader, null);
});
test("leader when only one candidate has any stated position", () => {
  const r = SCORE.score(A, { bb: { side: 1, w: 2 } }); // only H stated on bb; user picked against H
  assert.equal(r.cands.B.pct, null); assert.equal(r.cands.H.pct, 0); assert.equal(r.leader, "H");
  assert.deepEqual(r.partWays, ["bb"]);
});
test("encode/decode round-trips, ignores junk and unknown ids", () => {
  const ans = { cc: { side: 1, w: 3 }, aa: { side: null, w: 1 } };
  const enc = SCORE.encode(ans, true);
  assert.equal(enc, "a=aa:x.1,cc:1.3&p=1");
  const d = SCORE.decode("#a=aa:x.1,cc:1.3,zz:0.2,aa:9.9&p=1", ["aa", "bb", "cc"]);
  assert.deepEqual(d.ans, ans); assert.equal(d.power, true);
  assert.deepEqual(SCORE.decode("", ["aa"]).ans, {});
  assert.deepEqual(SCORE.decode("#garbage", ["aa"]).ans, {});
});
console.log(`${t} scoring tests passed`);
