import { describe, expect, it } from "vitest";

import {
  AUTHORITY_CHECKS,
  authorityTaskBody,
  claimSubmit,
  delegationBody,
  summarizeRefusal,
  summarizeTask,
  devTokenBody,
  errorGuidance,
  interactionBody,
  keepConversation,
  responseText,
  tokenFromResponse,
  turnsFromConversation,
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
    expect(delegation.delegate_subject).toBe("dev-user");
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
