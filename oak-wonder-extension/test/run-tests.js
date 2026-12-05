// Offline tests: node test/run-tests.js  (no network)
const fs = require("fs"), path = require("path"), P = require("../parse.js");
let fail = 0; const eq = (n, a, b) => { const ok = JSON.stringify(a) === JSON.stringify(b); if (!ok) fail++; console.log((ok ? "PASS " : "FAIL ") + n + (ok ? "" : ` got ${JSON.stringify(a)} want ${JSON.stringify(b)}`)); };
const html = fs.readFileSync(path.join(__dirname, "fixture-browse.html"), "utf8");
const scripts = [...html.matchAll(/<script(?![^>]*src)[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const st = P.extractState(scripts);
eq("state found", !!st, true);
eq("signal", P.signalFromState(st), { totalCount: 4821, median_evals: 40, max_evals: 300, sample_size: 7, rated_count: 5 });
eq("no state", P.extractState(["window.a=1"]), null);
eq("no ROOT_QUERY", P.signalFromState({ apolloState: {} }).error, "no ROOT_QUERY in page state");
eq("all zero reviews", P.signalFromState({ apolloState: { ROOT_QUERY: { "searchResources(x)": { totalCount: 3, resources: [{ __ref: "A" }] } }, A: { totalEvaluations: 0 } } }).median_evals, 0);
const doc = (title, html = "", body = "") => ({ title, querySelector: s => html && s.split(",").some(x => html.includes(x.trim().replace(/[#.\[\]"]/g, "").replace(/^name=/, ""))) ? {} : null, body: { innerText: body } });
eq("challenge title", P.looksLikeChallenge(doc("Just a moment...")), true);
eq("challenge turnstile", P.looksLikeChallenge(doc("TPT", "cf-turnstile")), true);
eq("challenge text", P.looksLikeChallenge(doc("TPT", "", "Verify you are human by completing")), true);
eq("normal page", P.looksLikeChallenge(doc("Snowman Activities | TPT", "", "4,821 results")), false);
eq("median even", P.median([1, 3, 5, 7]), 4);
process.exit(fail ? 1 : 0);
