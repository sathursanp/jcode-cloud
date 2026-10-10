import assert from "node:assert/strict";
import test from "node:test";
import { randomId } from "./random-id.ts";

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

test("randomId falls back to getRandomValues when crypto.randomUUID is absent", () => {
  const cryptoObject = globalThis.crypto;
  Object.defineProperty(cryptoObject, "randomUUID", { value: undefined, configurable: true });
  try {
    assert.equal(typeof cryptoObject.randomUUID, "undefined");
    const first = randomId();
    const second = randomId();
    assert.match(first, UUID_V4);
    assert.match(second, UUID_V4);
    assert.notEqual(first, second);
  } finally {
    delete cryptoObject.randomUUID;
  }
});
