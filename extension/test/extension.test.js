// @ts-check

const assert = require("node:assert/strict");
const { test } = require("node:test");
const extension = require("../src/extension.js");

test("activate et deactivate existent et ne lèvent rien", () => {
  assert.equal(
    extension.activate(/** @type {any} */ ({ subscriptions: [] })),
    undefined,
  );
  assert.equal(extension.deactivate(), undefined);
});
