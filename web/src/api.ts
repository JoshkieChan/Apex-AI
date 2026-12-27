export type InputPart =
  | { kind: "text"; text: string }
  | { kind: "image"; mediaId: string }
  | { kind: "audio"; mediaId: string };

export interface InteractionRequest {
  conversationId?: string;
  idempotencyKey?: string;
  outputAudio?: boolean;
  parts: InputPart[];
}

export interface InteractionPart {
  kind: string;
  text?: string;
  media_id?: string;
  provenance?: string;
  trust?: string;
}

export interface InteractionResponse {
  id: string;
  conversation_id: string;
  parts: InteractionPart[];
  speech_error?: string | null;
  provider?: string;
  model?: string;
}

export function interactionBody(request: InteractionRequest): Record<string, unknown> {
  const body: Record<string, unknown> = {
    output_modalities: request.outputAudio ? ["text", "audio"] : ["text"],
    parts: request.parts.map((part) => {
      if (part.kind === "text") {
        return { kind: "text", text: part.text };
      }
      return { kind: part.kind, media_id: part.mediaId };
    }),
  };
  if (request.conversationId) {
    body.conversation_id = request.conversationId;
  }
  if (request.idempotencyKey) {
    body.idempotency_key = request.idempotencyKey;
  }
  return body;
}

export function claimSubmit(inflight: { current: boolean }): boolean {
  if (inflight.current) {
    return false;
  }
  inflight.current = true;
  return true;
}

/**
 * The deterministic mock provider prefixes its echo with `turns:N`, where N is
 * how many earlier turns of history it received. That is fixture jargon, not
 * an answer, so present it in plain words and label the echo as an echo.
 */
export function cleanMockEcho(text: string): string {
  const match = /^turns:(\d+)\s+/.exec(text);
  if (!match) {
    return text;
  }
  const earlier = Number(match[1]);
  const noun = earlier === 1 ? "earlier turn" : "earlier turns";
  return `[mock echo — ${earlier} ${noun} in history] ${text.slice(match[0].length)}`;
}

export function responseText(response: InteractionResponse): {
  transcript: string;
  answer: string;
  audioId: string;
  speechError: string;
} {
  const transcript = response.parts.find((part) => part.kind === "transcript")?.text ?? "";
  const rawAnswer = response.parts.find((part) => part.kind === "text")?.text ?? "";
  // Only the mock emits the turns:N prefix; never relabel a real provider.
  const answer =
    response.provider === undefined || response.provider === "mock"
      ? cleanMockEcho(rawAnswer)
      : rawAnswer;
  const audioId = response.parts.find((part) => part.kind === "audio")?.media_id ?? "";
  return {
    transcript,
    answer,
    audioId,
    speechError: response.speech_error ?? "",
  };
}

export interface ConversationTurn {
  role: "user" | "assistant";
  text: string;
}

export interface StoredInteraction {
  request_text?: string | null;
  parts?: InteractionPart[];
}

export function turnsFromConversation(interactions: StoredInteraction[]): ConversationTurn[] {
  const turns: ConversationTurn[] = [];
  for (const interaction of interactions) {
    if (interaction.request_text) {
      turns.push({ role: "user", text: interaction.request_text });
    }
    const answer = interaction.parts?.find((part) => part.kind === "text")?.text;
    if (answer) {
      turns.push({ role: "assistant", text: cleanMockEcho(answer) });
    }
  }
  return turns;
}

/** True when the standalone response would just repeat the last assistant turn. */
export function isDuplicateAnswer(turns: ConversationTurn[], answer: string): boolean {
  if (!answer) {
    return false;
  }
  const lastAssistant = [...turns].reverse().find((turn) => turn.role === "assistant");
  return lastAssistant?.text === answer;
}

export function keepConversation(current: string, failed: boolean): string {
  return failed ? current : current;
}

export const DEV_PRINCIPALS = [
  { subject: "dev-user", label: "dev-user — allowed, approval for export/update" },
  { subject: "dev-restricted", label: "dev-restricted — no grants (see denial)" },
  { subject: "dev-approver", label: "dev-approver — approves other principals" },
  { subject: "dev-registrar", label: "dev-registrar — registers MCP fixture tools" },
  { subject: "dev-denied", label: "dev-denied — explicit deny" },
] as const;

export function devTokenBody(subject: string): Record<string, unknown> {
  return { subject };
}

export function tokenFromResponse(payload: { access_token?: string }): string {
  return payload.access_token ?? "";
}

export interface TokenClaims {
  subject: string | null;
  /** Epoch milliseconds, from the JWT `exp` claim. */
  expiresAt: number | null;
}

/**
 * Read `sub`/`exp` from a JWT payload for display only (loaded-principal and
 * expiry indicators). This does not verify the signature — the API validates
 * the token on every request, so a forged claim gains nothing here.
 */
export function decodeTokenClaims(token: string): TokenClaims {
  const empty: TokenClaims = { subject: null, expiresAt: null };
  const segments = token.trim().split(".");
  if (segments.length !== 3 || !segments[1]) {
    return empty;
  }
  try {
    const base64 = segments[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, "=");
    const bytes = Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
    const payload = JSON.parse(new TextDecoder().decode(bytes)) as {
      sub?: unknown;
      exp?: unknown;
    };
    return {
      subject: typeof payload.sub === "string" && payload.sub ? payload.sub : null,
      expiresAt:
        typeof payload.exp === "number" && Number.isFinite(payload.exp)
          ? payload.exp * 1000
          : null,
    };
  } catch {
    return empty;
  }
}

export function formatTokenExpiry(expiresAt: number | null, now: number): string {
  if (expiresAt === null) {
    return "expiry unknown — local dev tokens last 1 hour from minting";
  }
  const clock = new Date(expiresAt).toLocaleTimeString([], {
    hour: "numeric",
    minute: "2-digit",
  });
  if (expiresAt <= now) {
    return `expired at ${clock} — get a fresh token above`;
  }
  const minutes = Math.max(1, Math.round((expiresAt - now) / 60_000));
  return `expires at ${clock} (in about ${minutes} ${minutes === 1 ? "minute" : "minutes"})`;
}

export function errorGuidance(status: number, message: string): string {
  if (status === 401 || status === 403) {
    return `${message} Your local dev token may be missing, expired (tokens last 1 hour), or for a principal without this grant. Get a fresh dev-user token above, then try again.`;
  }
  if (status === 404) {
    return `${message} If you were minting a token, check the API is running on loopback, APEX_DEV_TOKEN_ISSUANCE=true, and the bootstrap value matches your .env.`;
  }
  return message;
}

export async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { error?: string; message?: string };
    return errorGuidance(
      response.status,
      body.message || body.error || `Request failed (${response.status})`,
    );
  } catch {
    return errorGuidance(response.status, `Request failed (${response.status})`);
  }
}

export type AuthorityCheckId = "allowed" | "denied" | "approval" | "delegation" | "mcp-fixture";

/** UI-side guidance for the mint route's deliberately uniform 404. */
export function bootstrapHint(status: number): string {
  return status === 404
    ? " Minting was refused without saying which check failed. Verify: the API/demo is running on 127.0.0.1:8000, you copied the full APEX_DEV_TOKEN_BOOTSTRAP value from .env with no quotes or trailing spaces, and you did not reload after forgetting it. The API intentionally returns the same 404 for a wrong bootstrap as for disabled issuance."
    : "";
}

export interface AuthorityCheck {
  id: AuthorityCheckId;
  title: string;
  guidance: string;
  request?: string;
  /** Loaded principal must be one of these; empty means bootstrap-driven. */
  requiredPrincipals: string[];
}

export const AUTHORITY_CHECKS: AuthorityCheck[] = [
  {
    id: "allowed",
    title: "Allowed + verified",
    guidance: "Run as dev-user. The grant allows text.analyze, so it executes and verification passes.",
    request: "Count the words in the following text: Apex keeps authority explicit",
    requiredPrincipals: ["dev-user"],
  },
  {
    id: "denied",
    title: "Default deny",
    guidance:
      "Switch to dev-restricted or dev-denied above, load that token, then run. No grant means no execution.",
    request: "Count the words in the following text: hello",
    requiredPrincipals: ["dev-restricted", "dev-denied"],
  },
  {
    id: "approval",
    title: "Approval by a different principal",
    guidance:
      "Run as dev-user. Export needs approval, and the mechanism is different-principal approval: the requesting principal cannot approve its own operation, so self-approval is refused and dev-approver (which holds the authority.approve grant) can complete it. That proves the principals differ; in local dev one person may hold both tokens, so it is not by itself proof of two distinct humans.",
    request:
      "Count the words in 'alpha beta' and export the analysis to the archive labeled team-archive",
    requiredPrincipals: ["dev-user"],
  },
  {
    id: "mcp-fixture",
    title: "MCP fixture tool under authority",
    guidance:
      "Fixture, not a live MCP server: registers the in-process records_lookup tool as dev-registrar, then runs it as dev-user under the records.lookup grant with verification. Discovery alone does not register or execute a tool.",
    request: "Look up fixture record alpha",
    // Bootstrap-driven: mints dev-registrar, then switches to dev-user.
    requiredPrincipals: [],
  },
  {
    id: "delegation",
    title: "Delegation cannot widen authority",
    guidance:
      "Run as dev-user. This attempts to delegate the control-plane authority.approve permission to dev-restricted — a different principal, so a refusal cannot be explained by the ban on delegating to yourself. Authority must refuse because control-plane permissions are non-delegable.",
    requiredPrincipals: ["dev-user"],
  },
];

export interface TaskApproval {
  id: string;
  capability_id: string;
  status: string;
  operation_hash?: string;
  canonical_payload?: Record<string, unknown>;
  canonical_bindings?: Record<string, unknown>;
  requested_by_principal_id?: string;
  requested_by_subject?: string | null;
  expires_at?: string;
}

export interface TaskExecution {
  capability_id: string;
  status: string;
  error_code?: string | null;
  attempt?: number;
  outcome_certainty?: string;
}

export interface TaskVerification {
  status: string;
  summary: string;
  checks: { name: string; passed: boolean; detail: string }[];
}

export interface TaskResponse {
  id: string;
  status: string;
  outcome_kind?: string | null;
  result?: Record<string, unknown> | null;
  error?: { code: string; message: string } | null;
  approvals?: TaskApproval[];
  executions?: TaskExecution[];
  plan?: {
    steps?: {
      step_index: number;
      capability_id: string;
      status: string;
      permission_key: string;
      risk: string;
      verification_kind: string;
    }[];
  } | null;
  verifications?: TaskVerification[];
}

export interface AuthorityCard {
  decision: string;
  status: string;
  execution: string;
  verification: string;
  detail: string;
  /** Display stamp, e.g. "Ran as dev-user". */
  ranAs: string;
  /** Subject the check ran as, for staleness comparison; "" when unknown. */
  ranAsPrincipal: string;
}

/**
 * A card is stale once the loaded token no longer belongs to the principal
 * that produced it (or no token is loaded). Stale cards stay visible as
 * evidence of that earlier run, but must not read as current results.
 */
export function isCardStale(
  card: AuthorityCard,
  loadedPrincipal: string | null,
  hasToken: boolean,
): boolean {
  if (!hasToken) {
    return true;
  }
  return card.ranAsPrincipal !== (loadedPrincipal ?? "");
}

export function authorityTaskBody(check: AuthorityCheck): Record<string, unknown> {
  return { request: check.request ?? "", project_key: "demo" };
}

export function delegationBody(now: Date = new Date()): Record<string, unknown> {
  return {
    // A different principal from the guided runner (dev-user): delegating to
    // yourself is refused earlier, which would prove nothing about the
    // control-plane permission being non-delegable.
    delegate_subject: "dev-restricted",
    permission_key: "authority.approve",
    resource_scope: "*",
    expires_at: new Date(now.getTime() + 2 * 60 * 60 * 1000).toISOString(),
  };
}

/**
 * "Verified" only when every verification passed and every individual check
 * inside them passed. One passing verification next to a failing one, or a
 * "passed" status containing a failed check, is not verified. No checks at
 * all is no evidence, so that is not verified either.
 */
export function allVerificationChecksPassed(verifications: TaskVerification[]): boolean {
  if (verifications.length === 0) {
    return false;
  }
  let checkCount = 0;
  for (const verification of verifications) {
    if (verification.status !== "passed") {
      return false;
    }
    for (const check of verification.checks) {
      checkCount += 1;
      if (!check.passed) {
        return false;
      }
    }
  }
  return checkCount > 0;
}

export function summarizeTask(task: TaskResponse, ranAsPrincipal = ""): AuthorityCard {
  const executions = task.executions ?? [];
  const verifications = task.verifications ?? [];
  const approvals = task.approvals ?? [];
  const verificationPassed = allVerificationChecksPassed(verifications);
  let decision = "Task finished";
  if (task.status === "awaiting_approval") {
    decision = "Approval required — not executed yet";
  } else if (task.outcome_kind === "denied" || task.error?.code === "permission_denied") {
    decision = "Denied by authority — nothing executed";
  } else if (task.status === "completed" && task.outcome_kind === "executed") {
    decision = verificationPassed
      ? "Allowed, executed, and verified"
      : verifications.length > 0
        ? "Allowed and executed — verification did not fully pass"
        : "Allowed and executed";
  } else if (task.status === "failed") {
    decision = "Failed — see detail";
  }
  const wordCount = task.result?.word_count;
  const steps = Array.isArray(task.result?.steps) ? task.result.steps : [];
  const stepOutput = steps
    .map((step) => {
      const output = (step as { output?: Record<string, unknown> }).output;
      const record = output?.record as { name?: string; status?: string } | undefined;
      return record?.name ? `Fixture record ${record.name}: status ${record.status ?? "unknown"}` : "";
    })
    .filter(Boolean)
    .join("; ");
  const execution =
    executions.length === 0
      ? "Executions: 0"
      : `Executions: ${executions.map((item) => `${item.capability_id} (${item.status})`).join(", ")}`;
  const verification =
    verifications.length === 0
      ? "Verification: none yet"
      : `Verification: ${verifications
          .map(
            (item) =>
              `${item.status} — ${item.summary} (${item.checks.filter((check) => check.passed).length}/${item.checks.length} checks passed)`,
          )
          .join("; ")}`;
  const details = [
    `Status: ${task.status}${task.outcome_kind ? ` · Outcome: ${task.outcome_kind}` : ""}`,
    typeof wordCount === "number" ? `Result: word_count ${wordCount}` : "",
    stepOutput ? `Result: ${stepOutput}` : "",
    ...(task.plan?.steps ?? []).map(
      (step) =>
        `Plan step ${step.step_index}: ${step.capability_id} (${step.status}, ` +
        `${step.permission_key}, risk ${step.risk}, verification ${step.verification_kind})`,
    ),
    ...executions.map(
      (item) =>
        `Execution: ${item.capability_id} attempt ${item.attempt ?? "?"} (${item.status}` +
        `${item.outcome_certainty ? `, outcome ${item.outcome_certainty}` : ""})`,
    ),
    ...approvals.flatMap((item) => approvalDetailLines(item)),
    ...verifications.flatMap((item) =>
      item.checks.map(
        (check) => `Verification check ${check.name}: ${check.passed ? "passed" : "failed"} — ${check.detail}`,
      ),
    ),
    task.error ? `Error: ${task.error.code} — ${task.error.message}` : "",
  ].filter(Boolean);
  return {
    decision,
    // Surface the server's refusal reason on the card face, not only in Detail.
    status: task.error ? `${details[0]} · ${task.error.code}: ${task.error.message}` : details[0],
    execution,
    verification,
    detail: details.join("\n"),
    ranAs: ranAsPrincipal ? `Ran as ${ranAsPrincipal}` : "Ran as an unknown principal",
    ranAsPrincipal,
  };
}

export function summarizeRefusal(
  status: number,
  code: string,
  message: string,
  ranAsPrincipal = "",
  attempt = "",
): AuthorityCard {
  return {
    decision: "Refused by authority",
    status: `HTTP ${status} · ${code}: ${message}`,
    execution: "Executions: 0",
    verification: "Verification: not applicable — the request never ran",
    // State what was attempted alongside the server's own reason, so the
    // detail cannot be read as proving more than the server actually said.
    detail: attempt ? `${attempt} Server response: ${message}` : message,
    ranAs: ranAsPrincipal ? `Ran as ${ranAsPrincipal}` : "Ran as an unknown principal",
    ranAsPrincipal,
  };
}

/**
 * The canonical principal is the token subject (confirmed against
 * GET /v1/principal when available), never a display label or the
 * select's current value. A known/selected principal is only a fallback
 * for an opaque token whose claims cannot be read.
 */
export function canonicalPrincipal(
  knownPrincipal: string | undefined,
  claimSubject: string | null,
): string | null {
  return claimSubject ?? knownPrincipal ?? null;
}

export function wrongPrincipal(check: AuthorityCheck, loadedPrincipal: string | null): boolean {
  return (
    check.requiredPrincipals.length > 0 &&
    (loadedPrincipal === null || !check.requiredPrincipals.includes(loadedPrincipal))
  );
}

/** Turn a fetch network failure into actionable local-demo guidance. */
export function networkErrorGuidance(caught: unknown, apiBase: string): string {
  const raw = caught instanceof Error ? caught.message : String(caught);
  if (/failed to fetch|networkerror|load failed/i.test(raw)) {
    return (
      `Could not reach the Apex API at ${apiBase}. Check that the demo/API is running ` +
      "(uv run python scripts/apex_demo.py in a second terminal), that it is listening on " +
      "127.0.0.1:8000, and that this page's origin is allowed by CORS " +
      "(APEX_CORS_ORIGINS). Then retry."
    );
  }
  return raw;
}

export function approvalDetailLines(approval: TaskApproval): string[] {
  const lines = [
    `Approval for ${approval.capability_id} (${approval.status})`,
    approval.operation_hash ? `Operation hash: ${approval.operation_hash}` : "",
    approval.expires_at ? `Expires: ${approval.expires_at}` : "",
    approval.requested_by_subject
      ? `Requested by: ${approval.requested_by_subject}` +
        (approval.requested_by_principal_id
          ? ` (principal id ${approval.requested_by_principal_id})`
          : "")
      : approval.requested_by_principal_id
        ? `Requested by principal id: ${approval.requested_by_principal_id}`
        : "",
    approval.canonical_payload
      ? `Payload: ${JSON.stringify(approval.canonical_payload)}`
      : "",
    approval.canonical_bindings
      ? `Bindings: ${JSON.stringify(approval.canonical_bindings)}`
      : "",
  ];
  return lines.filter(Boolean);
}
