import { expect, test } from "vitest"
import { band } from "./quality"

test.each([
  [10, "Excellent"],
  [9, "Excellent"],
  [8.99, "Good"],
  [7, "Good"],
  [6.99, "Needs improvement"],
  [6, "Needs improvement"],
  [5.99, "Priority review"],
  [0, "Priority review"],
  [null, "Unrated"],
] as const)("quality indicator for %s", (score, label) => expect(band(score).label).toBe(label))
