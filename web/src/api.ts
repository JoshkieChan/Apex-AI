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

export function responseText(response: InteractionResponse): {
  transcript: string;
  answer: string;
  audioId: string;
  speechError: string;
} {
  const transcript = response.parts.find((part) => part.kind === "transcript")?.text ?? "";
  const answer = response.parts.find((part) => part.kind === "text")?.text ?? "";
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
      turns.push({ role: "assistant", text: answer });
    }
  }
  return turns;
}

export function keepConversation(current: string, failed: boolean): string {
  return failed ? current : current;
}

export const DEV_PRINCIPALS = [
  { subject: "dev-user", label: "dev-user — allowed, approval for export/update" },
  { subject: "dev-restricted", label: "dev-restricted — no grants (see denial)" },
  { subject: "dev-approver", label: "dev-approver — approves other principals" },
  { subject: "dev-denied", label: "dev-denied — explicit deny" },
] as const;

export function devTokenBody(subject: string): Record<string, unknown> {
  return { subject };
}

export function tokenFromResponse(payload: { access_token?: string }): string {
  return payload.access_token ?? "";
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

export type AuthorityCheckId = "allowed" | "denied" | "approval" | "delegation";

export interface AuthorityCheck {
  id: AuthorityCheckId;
  title: string;
  guidance: string;
  request?: string;
}

export const AUTHORITY_CHECKS: AuthorityCheck[] = [
  {
    id: "allowed",
    title: "Allowed + verified",
    guidance: "Run as dev-user. The grant allows text.analyze, so it executes and verification passes.",
    request: "Count the words in the following text: Apex keeps authority explicit",
  },
  {
    id: "denied",
    title: "Default deny",
    guidance:
      "Switch to dev-restricted or dev-denied above, load that token, then run. No grant means no execution.",
    request: "Count the words in the following text: hello",
  },
  {
    id: "approval",
    title: "Approval by a different principal",
    guidance:
      "Run as dev-user. Export needs approval; self-approval is refused, then dev-approver can complete it.",
    request:
      "Count the words in 'alpha beta' and export the analysis to the archive labeled team-archive",
  },
  {
    id: "delegation",
    title: "Delegation cannot widen authority",
    guidance: "Attempts to delegate the control-plane approval permission. Authority must refuse.",
  },
];

export interface TaskApproval {
  id: string;
  capability_id: string;
  status: string;
}

export interface TaskExecution {
  capability_id: string;
  status: string;
  error_code?: string | null;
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
  verifications?: TaskVerification[];
}

export interface AuthorityCard {
  decision: string;
  status: string;
  execution: string;
  verification: string;
  detail: string;
}

export function authorityTaskBody(check: AuthorityCheck): Record<string, unknown> {
  return { request: check.request ?? "", project_key: "demo" };
}

export function delegationBody(now: Date = new Date()): Record<string, unknown> {
  return {
    delegate_subject: "dev-user",
    permission_key: "authority.approve",
    resource_scope: "*",
    expires_at: new Date(now.getTime() + 2 * 60 * 60 * 1000).toISOString(),
  };
}

export function summarizeTask(task: TaskResponse): AuthorityCard {
  const executions = task.executions ?? [];
  const verifications = task.verifications ?? [];
  const approvals = task.approvals ?? [];
  const verificationPassed = verifications.some((item) => item.status === "passed");
  let decision = "Task finished";
  if (task.status === "awaiting_approval") {
    decision = "Approval required — not executed yet";
  } else if (task.outcome_kind === "denied" || task.error?.code === "permission_denied") {
    decision = "Denied by authority — nothing executed";
  } else if (task.status === "completed" && task.outcome_kind === "executed") {
    decision = verificationPassed ? "Allowed, executed, and verified" : "Allowed and executed";
  } else if (task.status === "failed") {
    decision = "Failed — see detail";
  }
  const wordCount = task.result?.word_count;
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
    approvals.length
      ? `Approvals: ${approvals.map((item) => `${item.capability_id} (${item.status})`).join(", ")}`
      : "",
    task.error ? `Error: ${task.error.code} — ${task.error.message}` : "",
  ].filter(Boolean);
  return {
    decision,
    status: details[0],
    execution,
    verification,
    detail: details.join("\n"),
  };
}

export function summarizeRefusal(status: number, code: string, message: string): AuthorityCard {
  return {
    decision: "Refused by authority",
    status: `HTTP ${status} · ${code}`,
    execution: "Executions: 0",
    verification: "Verification: not applicable — the request never ran",
    detail: message,
  };
}
