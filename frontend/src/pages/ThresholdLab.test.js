import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Label under the retained threshold of the Labo du seuil page.
const source = readFileSync(
  new URL("./ThresholdLab.jsx", import.meta.url),
  "utf8",
);

describe("Labo du seuil label", () => {
  it("says the retained threshold was measured on test, without « une fois »", () => {
    expect(source).toContain("puis mesuré sur test : eval_hn.json.");
    expect(source).not.toContain("une fois sur test");
  });
});
