// Synchronous compatibility harness for the pure p1LiveModel tests.
// This does not compile JSX, load React, emulate a browser or replace Node gates.
function runLiveModelTests(model, tests) {
  const results = [];
  const same = (a, b) => Object.is(a, b) ||
    (a && b && typeof a === "object" && typeof b === "object" &&
     Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length &&
     Object.keys(a).every(key => Object.hasOwn(b, key) && same(a[key], b[key])));
  const assert = {
    equal(a, b) { if (!Object.is(a, b)) throw new Error(`Expected ${String(b)}, received ${String(a)}`); },
    deepEqual(a, b) { if (!same(a, b)) throw new Error("Deep equality failed"); },
    ok(value) { if (!value) throw new Error("Expected truthy value"); },
    throws(fn) { let threw = false; try { fn(); } catch { threw = true; } if (!threw) throw new Error("Expected exception"); },
    match(value, pattern) { if (!pattern.test(value)) throw new Error("Pattern did not match"); },
  };
  const test = (name, fn) => {
    try {
      const value = fn();
      if (value && typeof value.then === "function") throw new Error("Async tests are unsupported");
      results.push({ name, ok: true });
    } catch (error) { results.push({ name, ok: false, error: String(error.message) }); }
  };
  new Function("assert", "test", model.replace(/^export /mg, "") + "\n" +
    tests.replace(/^import .*;\r?\n/mg, ""))(assert, test);
  return { engine: "functions.exec V8 evaluator; synchronous compatibility harness; not Node/JSX/build",
    tests: results.length, failures: results.filter(item => !item.ok).length,
    errors: 0, skipped: 0, cases: results };
}
