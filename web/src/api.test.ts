import { describe, expect, it } from "vitest";

import {
  AUTHORITY_CHECKS,
  DEV_PRINCIPALS,
  approvalDetailLines,
  canonicalPrincipal,
  bootstrapHint,
  allVerificationChecksPassed,
  authorityTaskBody,
  claimSubmit,
  cleanMockEcho,
  decodeTokenClaims,
  delegationBody,
  devTokenBody,
  errorGuidance,
  formatTokenExpiry,
  interactionBody,
  isCardStale,
  isDuplicateAnswer,
  keepConversation,
  networkErrorGuidance,
  responseText,
  summarizeRefusal,
  summarizeTask,
  tokenFromResponse,
  turnsFromConversation,
  wrongPrincipal,
} from "./api";

describe("interaction request", () => {
  it("maps text, images, and audio without a principal", () => {
    const body = interactionBody({
      conversationId: "conversation-1",
      outputAudio: true,
      parts: [
        { kind: "text", text: "Compare these" },
        { kind: "image", mediaId: "image-1" },
        { kind: "audio", mediaId: "audio-1" },
      ],
    });
    expect(body).toEqual({
      conversation_id: "conversation-1",
      output_modalities: ["text", "audio"],
      parts: [
        { kind: "text", text: "Compare these" },
        { kind: "image", media_id: "image-1" },
        { kind: "audio", media_id: "audio-1" },
      ],
    });
    expect(body).not.toHaveProperty("principal_id");
    expect(body).not.toHaveProperty("idempotency_key");
  });

  it("sends one idempotency key and ignores a second submit", () => {
    const body = interactionBody({
      idempotencyKey: "turn-1",
      parts: [{ kind: "text", text: "hello" }],
    });
    expect(body.idempotency_key).toBe("turn-1");
    const inflight = { current: false };
    expect(claimSubmit(inflight)).toBe(true);
    expect(claimSubmit(inflight)).toBe(false);
    inflight.current = false;
    expect(claimSubmit(inflight)).toBe(true);
  });

  it("keeps the transcript distinct from the answer", () => {
    const parsed = responseText({
      id: "turn-1",
      conversation_id: "conversation-1",
      speech_error: "unsupported",
      parts: [
        { kind: "transcript", text: "heard", provenance: "derived" },
        { kind: "text", text: "answer", trust: "advisory" },
      ],
    });
    expect(parsed).toEqual({
      transcript: "heard",
      answer: "answer",
      audioId: "",
      speechError: "unsupported",
    });
  });

  it("keeps user and assistant turns in order", () => {
    const turns = turnsFromConversation([
      { request_text: "first question", parts: [{ kind: "text", text: "first answer" }] },
      { request_text: "second question", parts: [{ kind: "text", text: "second answer" }] },
    ]);
    expect(turns.map((turn) => `${turn.role}:${turn.text}`)).toEqual([
      "user:first question",
      "assistant:first answer",
      "user:second question",
      "assistant:second answer",
    ]);
  });

  it("keeps the conversation id when a turn fails", () => {
    expect(keepConversation("conversation-1", true)).toBe("conversation-1");
  });
});

describe("local dev token activation", () => {
  it("mints for a seeded principal without embedding a token", () => {
    expect(devTokenBody("dev-user")).toEqual({ subject: "dev-user" });
    expect(tokenFromResponse({ access_token: "minted" })).toBe("minted");
    expect(tokenFromResponse({})).toBe("");
  });

  it("explains expired or denied tokens instead of a raw error", () => {
    expect(errorGuidance(401, "Token expired.")).toContain("expired");
    expect(errorGuidance(401, "Token expired.")).toContain("1 hour");
    expect(errorGuidance(404, "Not found.")).toContain("APEX_DEV_TOKEN_ISSUANCE");
    expect(errorGuidance(500, "Boom.")).toBe("Boom.");
  });
});

describe("authority panel", () => {
  it("uses tester-guide task phrasings and a control-plane delegation attempt", () => {
    const allowed = AUTHORITY_CHECKS.find((check) => check.id === "allowed");
    expect(authorityTaskBody(allowed!)).toEqual({
      request: "Count the words in the following text: Apex keeps authority explicit",
      project_key: "demo",
    });
    const delegation = delegationBody(new Date("2026-12-25T00:00:00Z"));
    expect(delegation.permission_key).toBe("authority.approve");
    expect(delegation.delegate_subject).toBe("dev-restricted");
  });

  it("summarizes allowed+verified, denied, and awaiting-approval truthfully", () => {
    const allowed = summarizeTask({
      id: "t1",
      status: "completed",
      outcome_kind: "executed",
      result: { word_count: 4 },
      executions: [{ capability_id: "text.analyze", status: "completed" }],
      verifications: [
        {
          status: "passed",
          summary: "Deterministic checks passed.",
          checks: [{ name: "word_count", passed: true, detail: "4" }],
        },
      ],
    });
    expect(allowed.decision).toContain("Allowed, executed, and verified");
    expect(allowed.detail).toContain("word_count 4");

    const denied = summarizeTask({
      id: "t2",
      status: "failed",
      outcome_kind: "denied",
      error: { code: "permission_denied", message: "No grant." },
      executions: [],
      verifications: [],
    });
    expect(denied.decision).toContain("Denied by authority");
    expect(denied.execution).toContain("Executions: 0");

    const waiting = summarizeTask({
      id: "t3",
      status: "awaiting_approval",
      approvals: [{ id: "a1", capability_id: "records.export", status: "pending" }],
      executions: [],
      verifications: [],
    });
    expect(waiting.decision).toContain("Approval required");
    expect(waiting.detail).toContain("records.export (pending)");
  });

  it("summarizes delegation refusal without raw JSON", () => {
    const card = summarizeRefusal(403, "delegation_forbidden", "Control-plane permissions cannot be delegated.");
    expect(card.decision).toContain("Refused by authority");
    expect(card.status).toContain("delegation_forbidden");
  });
});

describe("rc4 audit fixes", () => {
  it("delegates to a different principal so refusal proves non-delegable control plane", () => {
    const delegation = delegationBody(new Date("2026-12-25T00:00:00Z"));
    // Not dev-user: the guided runner is dev-user, and self-delegation is
    // refused before the control-plane check, which would prove nothing.
    expect(delegation.delegate_subject).toBe("dev-restricted");
    expect(delegation.permission_key).toBe("authority.approve");
    const guidance = AUTHORITY_CHECKS.find((check) => check.id === "delegation")!.guidance;
    expect(guidance).toContain("dev-restricted");
    expect(guidance).toContain("non-delegable");
  });

  it("describes approval as a different-principal mechanism", () => {
    const approval = AUTHORITY_CHECKS.find((check) => check.id === "approval")!;
    expect(approval.title).toContain("different principal");
    expect(approval.guidance).toContain("different-principal");
    expect(approval.guidance).toContain("authority.approve");
    for (const check of AUTHORITY_CHECKS) {
      expect(`${check.title} ${check.guidance}`).not.toMatch(/four-eyes|two-person/i);
    }
  });

  it("says verified only when every verification check passed", () => {
    const base = {
      id: "t",
      status: "completed",
      outcome_kind: "executed",
      executions: [{ capability_id: "text.analyze", status: "completed" }],
    };
    const passed = {
      status: "passed",
      summary: "ok",
      checks: [{ name: "a", passed: true, detail: "" }],
    };
    const failedCheck = {
      status: "passed",
      summary: "claims passed",
      checks: [
        { name: "a", passed: true, detail: "" },
        { name: "b", passed: false, detail: "no" },
      ],
    };
    const failedVerification = {
      status: "failed",
      summary: "no",
      checks: [{ name: "a", passed: false, detail: "" }],
    };

    expect(allVerificationChecksPassed([passed])).toBe(true);
    expect(allVerificationChecksPassed([passed, failedCheck])).toBe(false);
    expect(allVerificationChecksPassed([passed, failedVerification])).toBe(false);
    expect(allVerificationChecksPassed([])).toBe(false);
    expect(
      allVerificationChecksPassed([{ status: "passed", summary: "empty", checks: [] }]),
    ).toBe(false);

    expect(summarizeTask({ ...base, verifications: [passed] }).decision).toContain("verified");
    const mixed = summarizeTask({ ...base, verifications: [passed, failedCheck] });
    expect(mixed.decision).not.toContain("and verified");
    expect(mixed.decision).toContain("verification did not fully pass");
    expect(summarizeTask({ ...base, verifications: [] }).decision).toBe("Allowed and executed");
  });

  it("stamps cards with the principal they ran as and detects staleness", () => {
    const card = summarizeTask(
      { id: "t", status: "completed", outcome_kind: "executed", executions: [], verifications: [] },
      "dev-user",
    );
    expect(card.ranAs).toBe("Ran as dev-user");
    expect(isCardStale(card, "dev-user", true)).toBe(false);
    expect(isCardStale(card, "dev-restricted", true)).toBe(true);
    expect(isCardStale(card, null, false)).toBe(true);

    const refusal = summarizeRefusal(
      403,
      "delegation_forbidden",
      "Control-plane permissions cannot be delegated.",
      "dev-user",
      "Attempted to delegate authority.approve to dev-restricted.",
    );
    expect(refusal.ranAs).toBe("Ran as dev-user");
    expect(refusal.detail).toContain("dev-restricted");
    expect(refusal.detail).toContain("Control-plane permissions cannot be delegated.");
  });

  it("decodes token subject and expiry for display, rejecting malformed tokens", () => {
    const payload = btoa(JSON.stringify({ sub: "dev-user", exp: 1_800_000_000 }))
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");
    expect(decodeTokenClaims(`header.${payload}.signature`)).toEqual({
      subject: "dev-user",
      expiresAt: 1_800_000_000_000,
    });
    expect(decodeTokenClaims("not-a-jwt")).toEqual({ subject: null, expiresAt: null });
    expect(decodeTokenClaims("a.!!!.c")).toEqual({ subject: null, expiresAt: null });
    expect(decodeTokenClaims("")).toEqual({ subject: null, expiresAt: null });
  });

  it("formats token expiry as a clock time with time remaining, or expired", () => {
    const now = new Date("2026-12-25T12:00:00").getTime();
    expect(formatTokenExpiry(now + 58 * 60_000, now)).toContain("in about 58 minutes");
    expect(formatTokenExpiry(now - 60_000, now)).toContain("expired");
    expect(formatTokenExpiry(now + 20_000, now)).toContain("in about 1 minute");
    expect(formatTokenExpiry(null, now)).toContain("expiry unknown");
  });

  it("replaces the mock turns:N prefix with a plain mock-echo label", () => {
    expect(cleanMockEcho("turns:0 hello")).toBe("[mock echo — 0 earlier turns in history] hello");
    expect(cleanMockEcho("turns:1 hello")).toBe("[mock echo — 1 earlier turn in history] hello");
    expect(cleanMockEcho("a real answer")).toBe("a real answer");
    expect(
      responseText({
        id: "i",
        conversation_id: "c",
        parts: [{ kind: "text", text: "turns:2 echoed" }],
      }).answer,
    ).toContain("[mock echo");
    expect(
      turnsFromConversation([{ request_text: "hi", parts: [{ kind: "text", text: "turns:0 hi" }] }])[1]
        .text,
    ).not.toContain("turns:");
  });

  it("detects a response that would duplicate the last assistant turn", () => {
    const turns = [
      { role: "user" as const, text: "hi" },
      { role: "assistant" as const, text: "[mock echo — 0 earlier turns in history] hi" },
    ];
    expect(isDuplicateAnswer(turns, turns[1].text)).toBe(true);
    expect(isDuplicateAnswer(turns, "something else")).toBe(false);
    expect(isDuplicateAnswer([], "hi")).toBe(false);
    expect(isDuplicateAnswer(turns, "")).toBe(false);
    // A non-mock provider answer is never relabeled as a mock echo.
    expect(
      responseText({
        id: "i",
        conversation_id: "c",
        provider: "anthropic",
        parts: [{ kind: "text", text: "turns:2 is what the user asked about" }],
      }).answer,
    ).toBe("turns:2 is what the user asked about");
  });
});

describe("rc5 activation", () => {
  it("lists all five seeded principals including registrar", () => {
    expect(DEV_PRINCIPALS.map((item) => item.subject)).toEqual([
      "dev-user", "dev-restricted", "dev-approver", "dev-registrar", "dev-denied",
    ]);
  });
  it("explains the uniform mint 404 without an oracle", () => {
    expect(bootstrapHint(404)).toContain("APEX_DEV_TOKEN_BOOTSTRAP");
    expect(bootstrapHint(200)).toBe("");
  });
  it("labels the MCP check as fixture, not live", () => {
    const check = AUTHORITY_CHECKS.find((item) => item.id === "mcp-fixture")!;
    expect(check.guidance).toContain("not a live MCP server");
    expect(check.request).toBe("Look up fixture record alpha");
  });
});

describe("rc6 canonical principal and guards", () => {
  it("prefers the token subject over a selected/display principal", () => {
    expect(canonicalPrincipal("dev-registrar", "dev-user")).toBe("dev-user");
    expect(canonicalPrincipal("dev-user", null)).toBe("dev-user");
    expect(canonicalPrincipal(undefined, null)).toBeNull();
  });

  it("MCP card ran as canonical dev-user, so it is not stale on load", () => {
    const card = summarizeTask(
      { id: "t", status: "completed", outcome_kind: "executed", executions: [], verifications: [] },
      "dev-user",
    );
    expect(card.ranAsPrincipal).toBe("dev-user");
    expect(isCardStale(card, "dev-user", true)).toBe(false);
  });

  it("guards each check by its required principal; MCP is bootstrap-only", () => {
    const byId = Object.fromEntries(AUTHORITY_CHECKS.map((check) => [check.id, check]));
    expect(wrongPrincipal(byId.allowed, "dev-restricted")).toBe(true);
    expect(wrongPrincipal(byId.allowed, "dev-user")).toBe(false);
    expect(wrongPrincipal(byId.denied, "dev-user")).toBe(true);
    expect(wrongPrincipal(byId.denied, "dev-denied")).toBe(false);
    expect(wrongPrincipal(byId.approval, "dev-approver")).toBe(true);
    expect(wrongPrincipal(byId.delegation, "dev-restricted")).toBe(true);
    expect(wrongPrincipal(byId["mcp-fixture"], null)).toBe(false);
  });

  it("gives network-error guidance with API/CORS checks", () => {
    const message = networkErrorGuidance(new Error("Failed to fetch"), "http://127.0.0.1:8000");
    expect(message).toContain("127.0.0.1:8000");
    expect(message).toContain("CORS");
    expect(networkErrorGuidance(new Error("boom"), "http://x")).toBe("boom");
  });

  it("renders approval payload, hash, and expiry for review", () => {
    const lines = approvalDetailLines({
      id: "a",
      capability_id: "archive.export",
      status: "pending",
      operation_hash: "abc123",
      canonical_payload: { label: "team-archive" },
      canonical_bindings: { source: "step-0" },
      expires_at: "2026-12-27T00:00:00Z",
    }).join("\n");
    expect(lines).toContain("abc123");
    expect(lines).toContain("team-archive");
    expect(lines).toContain("2026-12-27");
  });

  it("names the approval requester by subject, not only by UUID", () => {
    const lines = approvalDetailLines({
      id: "a",
      capability_id: "records.export",
      status: "pending",
      requested_by_principal_id: "00000000-0000-4000-8000-000000000001",
      requested_by_subject: "dev-user",
    }).join("\n");
    expect(lines).toContain("Requested by: dev-user");
  });
});
