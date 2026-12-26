import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { App } from "./App";
import appSource from "./App.tsx?raw";
import apiSource from "./api.ts?raw";

describe("App initial render", () => {
  const html = renderToString(<App />);

  it("labels the chat as a mock-echo interaction surface before sending", () => {
    expect(html).toContain("Before you send");
    expect(html).toContain("deterministic mock echo");
    expect(html).toContain("interaction surface");
    expect(html).toContain("not a real model answer");
    // The turns:N jargon is explained, not left for the reader to decode.
    expect(html).toContain("earlier turns it received");
  });

  it("shows the loaded-principal indicator and memory-only forget affordances", () => {
    expect(html).toContain("No token loaded yet.");
    expect(html).toContain("Forget bootstrap");
    expect(html).toContain("Forget token and clear results");
    expect(html).toContain("memory only");
    expect(html).toContain("never written to browser storage");
    // Enter submits the bootstrap form.
    expect(html).toContain("pressing Enter submits");
  });

  it("uses different-principal approval wording", () => {
    expect(html).toContain("approval by a different principal");
    expect(html).not.toMatch(/four-eyes|two-person/i);
  });
});

describe("session secrets are memory-only", () => {
  it("never persists the token or bootstrap value to browser storage", () => {
    for (const source of [appSource, apiSource]) {
      expect(source).not.toContain("sessionStorage");
      expect(source).not.toContain("localStorage");
    }
  });

  it("does not use four-eyes or two-person approval wording in the UI source", () => {
    for (const source of [appSource, apiSource]) {
      expect(source).not.toMatch(/four-eyes|two-person/i);
    }
  });
});
