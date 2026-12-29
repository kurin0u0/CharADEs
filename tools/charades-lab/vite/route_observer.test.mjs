import assert from "node:assert/strict";
import test from "node:test";
import {endpoint, observe} from "./route_observer.mjs";

const rules = [
  {method:"POST", path:"/api/items"},
  {method:"GET", path:"/api/items/:id"},
  {method:"GET", path:"/api/items/recent"},
];

test("match by method and template, never attribute ambiguous or unrelated requests", () => {
  assert.equal(endpoint(rules, "POST", "/api/items?private=1"), 0);
  assert.equal(endpoint(rules, "GET", "/api/items/45?private=2"), 1);
  for (const path of ["/api/items/recent", "/api/items/", "/api/items/2/x", "/api/items"]) {
    assert.equal(endpoint(rules, "GET", path), -1);
  }
  assert.equal(endpoint(rules, "DELETE", "/api/items/45"), -1);
});

test("a failed observer cannot interrupt an API response", () => {
  assert.doesNotThrow(() => observe({fd:-1, routes:rules}, 1, "GET", "/api/items/1", 200));
});
