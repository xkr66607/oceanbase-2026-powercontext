import assert from "node:assert/strict";
import test from "node:test";
import { sanitiseFulltextQuery } from "../server/store.mjs";

test("full-text sanitiser keeps Chinese terms and strips query syntax", () => {
  assert.equal(
    sanitiseFulltextQuery("seekdb 的混合检索是怎么融合的？"),
    "seekdb 的混合检索是怎么融合的",
  );
  assert.equal(sanitiseFulltextQuery('"数据库" AND (连接池) OR *'), "数据库 AND 连接池 OR");
  assert.equal(sanitiseFulltextQuery("a+b && c || d ~ e"), "a b c d e");
});

test("full-text sanitiser normalises width and whitespace", () => {
  assert.equal(sanitiseFulltextQuery("  ＩＮＴ８　量化  "), "INT8 量化");
  assert.equal(sanitiseFulltextQuery("\n\nRRF\t融合\n"), "RRF 融合");
});

test("full-text sanitiser caps query length", () => {
  const result = sanitiseFulltextQuery("数".repeat(500));
  assert.equal(result.length, 120);
});

test("evaluation dataset has unique docs, queries and valid qrels", async () => {
  const fs = await import("node:fs");
  const dataset = JSON.parse(fs.readFileSync("benchmarks/dataset.json", "utf8"));
  assert.ok(dataset.docs.length >= 20);
  assert.ok(dataset.queries.length >= 10);
  const docIds = new Set(dataset.docs.map((doc) => doc.id));
  assert.equal(docIds.size, dataset.docs.length);
  const queryIds = new Set(dataset.queries.map((query) => query.id));
  assert.equal(queryIds.size, dataset.queries.length);
  for (const query of dataset.queries) {
    assert.ok(Object.keys(query.qrels).length > 0);
    for (const id of Object.keys(query.qrels)) {
      assert.ok(docIds.has(id), `unknown qrel document ${id}`);
    }
  }
});

test("quality report covers all three precision variants", async () => {
  const fs = await import("node:fs");
  const report = JSON.parse(fs.readFileSync("benchmarks/quality-results.json", "utf8"));
  assert.deepEqual(
    report.variants.map((variant) => variant.variant),
    ["fp32", "fp16", "int8"],
  );
  for (const variant of report.variants) {
    assert.ok(variant.ranking.recall5 >= 0 && variant.ranking.recall5 <= 1);
    assert.ok(variant.ranking.ndcg10 >= 0 && variant.ranking.ndcg10 <= 1);
    assert.ok(variant.modelMiB > 0);
  }
  assert.ok(report.variants[2].modelBytes < report.variants[0].modelBytes);
});