import { describe, expect, it } from "vitest";
import { parseManifest } from "./renderManifest";
import demo from "../../public/project_manifest.json";

describe("renderManifest", () => {
  it("parses demo project_manifest.json", () => {
    const m = parseManifest(demo);
    expect(m.manifestVersion).toBe("3.0");
    expect(m.shots.length).toBeGreaterThan(0);
    expect(m.fps).toBe(24);
  });

  it("rejects bad version", () => {
    expect(() => parseManifest({ ...demo, manifestVersion: "2.0" })).toThrow();
  });
});
