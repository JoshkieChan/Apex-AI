import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  AUTHORITY_CHECKS,
  DEV_PRINCIPALS,
  approvalDetailLines,
  authorityTaskBody,
  bootstrapHint,
  canonicalPrincipal,
  claimSubmit,
  decodeTokenClaims,
  delegationBody,
  devTokenBody,
  formatTokenExpiry,
  interactionBody,
  isCardStale,
  isDuplicateAnswer,
  keepConversation,
  networkErrorGuidance,
  readError,
  responseText,
  summarizeRefusal,
  summarizeTask,
  tokenFromResponse,
  turnsFromConversation,
  wrongPrincipal,
  type AuthorityCard,
  type AuthorityCheck,
  type ConversationTurn,
  type InputPart,
  type TaskApproval,
  type TaskResponse,
} from "./api";
import { recordingToWav } from "./wav";

const apiBase = import.meta.env.VITE_API_BASE || "http://127.0.0.1:8000";

export function App() {
  // Token, bootstrap value, and conversation id live in memory only for this
  // tab session. Nothing here is written to browser storage, so reloading
  // the page clears all three.
  const [token, setToken] = useState("");
  const [loadedPrincipal, setLoadedPrincipal] = useState<string | null>(null);
  const [tokenExpiresAt, setTokenExpiresAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [text, setText] = useState("");
  const [images, setImages] = useState<File[]>([]);
  const [audio, setAudio] = useState<File | null>(null);
  const [recordState, setRecordState] = useState("idle");
  const [busy, setBusy] = useState(false);
  const [chatError, setChatError] = useState("");
  const [transcript, setTranscript] = useState("");
  const [answer, setAnswer] = useState("");
  const [speechError, setSpeechError] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const [wantAudio, setWantAudio] = useState(false);
  const [conversationId, setConversationId] = useState("");
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [bootstrap, setBootstrap] = useState("");
  // True once a mint succeeded with this bootstrap value: it is then retained
  // in memory for reuse (approval step) until forgotten.
  const [bootstrapHeld, setBootstrapHeld] = useState(false);
  const [principal, setPrincipal] = useState<string>("dev-user");
  const [tokenStatus, setTokenStatus] = useState("");
  const [tokenError, setTokenError] = useState("");
  const [providerInfo, setProviderInfo] = useState("");
  const [authorityCards, setAuthorityCards] = useState<Record<string, AuthorityCard>>({});
  const [authorityErrors, setAuthorityErrors] = useState<Record<string, string>>({});
  const [authorityBusy, setAuthorityBusy] = useState("");
  const [pendingApprovalId, setPendingApprovalId] = useState("");
  const [pendingRequester, setPendingRequester] = useState("");
  const [approvalError, setApprovalError] = useState("");
  const [approvalNote, setApprovalNote] = useState("");
  const [pendingApproval, setPendingApproval] = useState<TaskApproval | null>(null);
  const [mintBusy, setMintBusy] = useState(false);
  const [apiHealth, setApiHealth] = useState("checking…");
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const spokenUrl = useRef("");
  const previewUrls = useRef<string[]>([]);
  const sending = useRef(false);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function probe() {
      try {
        const response = await fetch(`${apiBase}/health`);
        const body = (await response.json().catch(() => ({}))) as {
          status?: string;
          version?: string;
          schema_revision?: string;
        };
        if (!cancelled) {
          setApiHealth(
            response.ok
              ? `API reachable at ${apiBase} — status ${body.status ?? "ok"}` +
                  `${body.version ? `, version ${body.version}` : ""}` +
                  `${body.schema_revision ? `, schema ${body.schema_revision}` : ""}.`
              : `API at ${apiBase} answered HTTP ${response.status}; it may not be ready.`,
          );
        }
      } catch {
        if (!cancelled) {
          setApiHealth(
            `API not reachable at ${apiBase}. Start the demo/API ` +
              "(uv run python scripts/apex_demo.py) and check CORS origins.",
          );
        }
      }
    }
    void probe();
    const timer = window.setInterval(() => void probe(), 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const tokenExpired = token.length > 0 && tokenExpiresAt !== null && tokenExpiresAt <= now;
  const loadedLabel = loadedPrincipal ?? "an unknown principal (pasted token; the API validates it)";

  function saveToken(value: string, knownPrincipal?: string) {
    if (value !== token) {
      // A conversation belongs to one principal. Switching tokens starts a
      // fresh conversation instead of hitting "conversation not found".
      // Authority cards are kept but dimmed as stale (see isCardStale).
      setConversationId("");
      setTurns([]);
      setHistoryError("");
      setAnswer("");
      setTranscript("");
      setProviderInfo("");
    }
    const claims = decodeTokenClaims(value);
    const canonical = value ? canonicalPrincipal(knownPrincipal, claims.subject) : null;
    if (canonical !== loadedPrincipal) {
      // A pending approval belongs to the previous principal's run.
      setPendingApprovalId("");
      setPendingApproval(null);
      setPendingRequester("");
      setApprovalNote("");
      setApprovalError("");
    }
    setLoadedPrincipal(canonical);
    setTokenExpiresAt(
      value ? (claims.expiresAt ?? (knownPrincipal ? Date.now() + 60 * 60 * 1000 : null)) : null,
    );
    setToken(value);
  }

  function forgetToken() {
    saveToken("");
    setAuthorityCards({});
    setAuthorityErrors({});
    setPendingApprovalId("");
    setPendingRequester("");
    setApprovalNote("");
    setApprovalError("");
    setTokenStatus("Token forgotten and results cleared. Nothing was stored to clear elsewhere.");
  }

  function forgetBootstrap() {
    setBootstrap("");
    setBootstrapHeld(false);
  }

  async function mintToken(subject: string): Promise<string> {
    const response = await fetch(`${apiBase}/v1/dev/tokens`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Apex-Dev-Bootstrap": bootstrap },
      body: JSON.stringify(devTokenBody(subject)),
    });
    if (!response.ok) {
      throw new Error((await readError(response)) + bootstrapHint(response.status));
    }
    const minted = tokenFromResponse((await response.json()) as { access_token?: string });
    if (!minted) throw new Error("The API did not return a token.");
    setBootstrapHeld(true);
    return minted;
  }

  async function getDevToken(event: FormEvent) {
    event.preventDefault();
    const selected = principal;
    setTokenStatus("");
    setTokenError("");
    setMintBusy(true);
    try {
      const minted = await mintToken(selected);
      saveToken(minted, selected);
      // The bootstrap value stays in memory for this tab session so the
      // approval step can mint dev-approver without re-entry. It is never
      // written to storage; "Forget bootstrap" clears it.
      const expiresAt = decodeTokenClaims(minted).expiresAt ?? Date.now() + 60 * 60 * 1000;
      setTokenStatus(
        `Local dev token for ${selected} loaded — it ${formatTokenExpiry(expiresAt, Date.now())}. ` +
          "The bootstrap value is held in memory only; forget it below when you are done.",
      );
    } catch (caught) {
      setTokenError(networkErrorGuidance(caught, apiBase));
    } finally {
      setMintBusy(false);
    }
  }

  async function loadHistory(id: string) {
    if (!id || !token) {
      return;
    }
    setHistoryError("");
    const response = await fetch(`${apiBase}/v1/conversations/${id}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) {
      setHistoryError(await readError(response));
      return;
    }
    const payload = (await response.json()) as {
      interactions?: Parameters<typeof turnsFromConversation>[0];
    };
    setTurns(turnsFromConversation(payload.interactions ?? []));
  }

  function startNewConversation() {
    setConversationId("");
    setTurns([]);
    setHistoryError("");
    setChatError("");
    setAnswer("");
    setTranscript("");
  }

  useEffect(() => {
    return () => {
      if (spokenUrl.current) {
        URL.revokeObjectURL(spokenUrl.current);
      }
      previewUrls.current.forEach((url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    if (!conversationId || !token) {
      return;
    }
    void loadHistory(conversationId).catch((caught: unknown) => {
      setHistoryError(caught instanceof Error ? caught.message : "The conversation could not be read.");
    });
    // loadHistory reads the current token; re-run when either changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId, token]);

  async function postAuthority(path: string, bearer: string, body: Record<string, unknown>) {
    return fetch(`${apiBase}${path}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${bearer}`, "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  async function runAuthorityCheck(check: AuthorityCheck) {
    const ranAsPrincipal = loadedPrincipal ?? "";
    setAuthorityBusy(check.id);
    setAuthorityErrors((errors) => ({ ...errors, [check.id]: "" }));
    if (check.id === "approval") {
      setApprovalError("");
      setPendingApprovalId("");
      setPendingApproval(null);
      setPendingRequester("");
      setApprovalNote("");
    }
    try {
      if (check.id === "mcp-fixture") {
        if (!bootstrap) {
          throw new Error(
            "Enter the bootstrap value from .env in step 1 first: this check mints dev-registrar to register the fixture tool, then dev-user to run it.",
          );
        }
        const registrar = await mintToken("dev-registrar");
        const add = await postAuthority("/v1/mcp/servers", registrar, {
          server_key: "fixture",
          display_name: "In-process MCP fixture (not a live server)",
        });
        if (!add.ok) {
          // No blanket 400 swallow: a conflict or validation error is shown
          // as the server stated it.
          throw new Error(await readError(add));
        }
        const discover = await postAuthority("/v1/mcp/servers/fixture/discover", registrar, {});
        if (!discover.ok) throw new Error(await readError(discover));
        const discovered = (await discover.json()) as {
          tools?: { id: string; tool_name: string }[];
        };
        const lookup = discovered.tools?.find((tool) => tool.tool_name === "records_lookup");
        if (!lookup) throw new Error("Fixture discovery did not return records_lookup.");
        const register = await postAuthority(`/v1/mcp/tools/${lookup.id}/register`, registrar, {
          risk: "low",
          permission_key: "records.lookup",
          verification_kind: "records.lookup",
        });
        if (!register.ok) throw new Error(await readError(register));
        const user = await mintToken("dev-user");
        saveToken(user, "dev-user");
        setPrincipal("dev-user");
        setTokenStatus(
          "Token switched to dev-user for this check; the fixture tool was " +
            "registered as dev-registrar. The principal select now shows dev-user.",
        );
        const response = await postAuthority("/v1/tasks", user, authorityTaskBody(check));
        if (!response.ok) throw new Error(await readError(response));
        const task = (await response.json()) as TaskResponse;
        setAuthorityCards((cards) => ({
          ...cards,
          [check.id]: {
            ...summarizeTask(task, "dev-user"),
            ranAs: "Ran as dev-user · tool registered as dev-registrar",
          },
        }));
        return;
      }
      if (check.id === "delegation") {
        const response = await postAuthority("/v1/delegations", token, delegationBody());
        if (!response.ok) {
          const body = (await response.json().catch(() => ({}))) as {
            error?: string;
            message?: string;
          };
          setAuthorityCards((cards) => ({
            ...cards,
            [check.id]: summarizeRefusal(
              response.status,
              body.error ?? "delegation_forbidden",
              body.message ?? "Delegation was refused.",
              ranAsPrincipal,
              "Attempted to delegate authority.approve to dev-restricted.",
            ),
          }));
          return;
        }
        throw new Error("Delegation unexpectedly succeeded; authority should have refused it.");
      }
      const response = await postAuthority("/v1/tasks", token, authorityTaskBody(check));
      if (!response.ok) {
        throw new Error(await readError(response));
      }
      const task = (await response.json()) as TaskResponse;
      const card = summarizeTask(task, ranAsPrincipal);
      if (check.id === "approval" && task.status === "awaiting_approval") {
        const approval = task.approvals?.find((item) => item.status === "pending");
        if (approval) {
          setPendingApprovalId(approval.id);
          setPendingApproval(approval);
          setPendingRequester(ranAsPrincipal);
          const self = await postAuthority(`/v1/approvals/${approval.id}/decision`, token, {
            decision: "approved",
            reason: "Self-approval attempt from the authority panel (expected to be refused).",
          });
          const selfBody = (await self.json().catch(() => ({}))) as {
            error?: string;
            message?: string;
          };
          setApprovalNote(
            self.ok
              ? "Self-approval unexpectedly succeeded."
              : `Self-approval refused (HTTP ${self.status} ${selfBody.error ?? ""}): ${selfBody.message ?? "the requesting principal cannot approve its own operation."} Approval requires a different principal holding authority.approve — approve as dev-approver below.`,
          );
        }
      }
      setAuthorityCards((cards) => ({ ...cards, [check.id]: card }));
    } catch (caught) {
      setAuthorityErrors((errors) => ({
        ...errors,
        [check.id]: networkErrorGuidance(caught, apiBase),
      }));
    } finally {
      setAuthorityBusy("");
    }
  }

  async function approveAsApprover(event: FormEvent) {
    event.preventDefault();
    if (!pendingApprovalId) {
      return;
    }
    if (!bootstrap) {
      setApprovalError("Enter the bootstrap value from your .env to mint a dev-approver token.");
      return;
    }
    setAuthorityBusy("approval-decision");
    setApprovalError("");
    try {
      const approverToken = await mintToken("dev-approver");
      const decision = await postAuthority(
        `/v1/approvals/${pendingApprovalId}/decision`,
        approverToken,
        {
          decision: "approved",
          reason:
            "The approval payload, bindings, operation hash, and expiry shown in the authority panel were reviewed.",
        },
      );
      if (!decision.ok) {
        throw new Error(await readError(decision));
      }
      const task = (await decision.json()) as TaskResponse;
      const card = summarizeTask(task, pendingRequester);
      setAuthorityCards((cards) => ({
        ...cards,
        approval: {
          ...card,
          ranAs: `Ran as ${pendingRequester || "an unknown principal"} · approved as dev-approver (a different principal)`,
        },
      }));
      setApprovalNote(
        "Approved by dev-approver, a different principal from the requester, through the " +
          "different-principal approval mechanism. The task completed.",
      );
      setPendingApprovalId("");
      setPendingApproval(null);
    } catch (caught) {
      setApprovalError(caught instanceof Error ? caught.message : "Approval failed.");
    } finally {
      setAuthorityBusy("");
    }
  }

  async function toggleRecording() {
    if (!navigator.mediaDevices || typeof MediaRecorder === "undefined") {
      setRecordState("unsupported");
      return;
    }
    if (recorder.current && recorder.current.state === "recording") {
      recorder.current.stop();
      setRecordState("stopped");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const media = new MediaRecorder(stream);
      chunks.current = [];
      media.ondataavailable = (event) => {
        if (event.data.size > 0) {
          chunks.current.push(event.data);
        }
      };
      media.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        const blob = new Blob(chunks.current, { type: media.mimeType || "audio/webm" });
        void recordingToWav(blob).then(
          (file) => setAudio(file),
          (caught: unknown) =>
            setChatError(caught instanceof Error ? caught.message : "The recording could not be converted."),
        );
      };
      media.start();
      recorder.current = media;
      setRecordState("recording");
    } catch (caught) {
      setChatError(
        caught instanceof Error ? caught.message : "Microphone access was not granted.",
      );
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!claimSubmit(sending)) {
      return;
    }
    setBusy(true);
    setChatError("");
    setAudioUrl("");
    try {
      const parts: InputPart[] = [];
      if (text.trim()) {
        parts.push({ kind: "text", text: text.trim() });
      }
      for (const image of images) {
        parts.push({ kind: "image", mediaId: await upload(image) });
      }
      if (audio) {
        parts.push({ kind: "audio", mediaId: await upload(audio) });
      }
      if (parts.length === 0) {
        throw new Error("Add text, an image, or audio.");
      }
      const response = await fetch(`${apiBase}/v1/interactions`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(
          interactionBody({
            conversationId: conversationId || undefined,
            idempotencyKey: crypto.randomUUID(),
            parts,
            outputAudio: wantAudio,
          }),
        ),
      });
      if (!response.ok) {
        setConversationId(keepConversation(conversationId, true));
        throw new Error(await readError(response));
      }
      const body = (await response.json()) as Parameters<typeof responseText>[0];
      const parsed = responseText(body);
      setConversationId(body.conversation_id);
      await loadHistory(body.conversation_id);
      setTranscript(parsed.transcript);
      setAnswer(parsed.answer);
      setProviderInfo(
        body.provider
          ? `Provider: ${body.provider}${body.model ? ` · Model: ${body.model}` : ""}. Model output is advisory; grants, different-principal approval, and verification are enforced by the API, not the model.`
          : "",
      );
      setSpeechError(parsed.speechError);
      if (parsed.audioId) {
        const spoken = await fetch(`${apiBase}/v1/media/${parsed.audioId}/content`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (spoken.ok) {
          if (spokenUrl.current) {
            URL.revokeObjectURL(spokenUrl.current);
          }
          spokenUrl.current = URL.createObjectURL(await spoken.blob());
          setAudioUrl(spokenUrl.current);
        }
      }
    } catch (caught) {
      setChatError(networkErrorGuidance(caught, apiBase));
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  async function upload(file: File): Promise<string> {
    const body = new FormData();
    body.append("file", file);
    const response = await fetch(`${apiBase}/v1/media`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body,
    });
    if (!response.ok) {
      throw new Error(await readError(response));
    }
    const payload = (await response.json()) as { id?: string };
    if (!payload.id) {
      throw new Error("The upload did not return media.");
    }
    return payload.id;
  }

  const recording =
    typeof MediaRecorder === "undefined" ? "Recording is not available in this browser." : recordState;
  const duplicateAnswer = isDuplicateAnswer(turns, answer);

  return (
    <main>
      <h1>Apex</h1>
      <p>
        Models propose, authority decides. Text, images, and audio use the same Apex API, where
        grants, approval by a different principal, and deterministic verification are enforced
        outside the model. The default provider is a deterministic mock that echoes your input —
        the authority checks below, not the chat, are where decisions are visible.
      </p>
      <p>
        Scope: this is a local development tester UI for seeded principals, with a mock
        provider by default. It is not a production admin console or chat product. The
        authority checks below are the decision evidence; chat replies are not.
      </p>
      <p aria-live="polite">{apiHealth}</p>
      <section aria-label="Local dev token">
        <h2>1. Start here: enter the bootstrap value once</h2>
        <p>
          The one first path: run the demo, open this UI, enter the bootstrap value once, then
          run the authority checks. There is no account and no provided token: your own local API
          mints one. Enter the{" "}
          <code>APEX_DEV_TOKEN_BOOTSTRAP</code> value from your <code>.env</code>, pick a seeded
          principal, and load a token (pressing Enter submits). The bootstrap value and the token
          are held in memory only for this tab session — never written to browser storage — so
          reloading the page clears them, and you can forget either below. Tokens expire 1 hour
          after minting. Start the API first with <code>uv run python scripts/apex_demo.py</code>;
          curl and pasted tokens are the advanced path in <code>docs/development.md</code>.
        </p>
        <form onSubmit={(event) => void getDevToken(event)}>
          <label>
            Bootstrap value from your .env (memory only, never stored)
            <input
              type="password"
              autoComplete="off"
              value={bootstrap}
              onChange={(event) => setBootstrap(event.target.value)}
            />
          </label>
          <label>
            Principal
            <select value={principal} onChange={(event) => setPrincipal(event.target.value)}>
              {DEV_PRINCIPALS.map((item) => (
                <option key={item.subject} value={item.subject}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <div className="row">
            <button type="submit" disabled={bootstrap.length === 0 || mintBusy}>
              {mintBusy ? "Minting…" : "Get local dev token"}
            </button>
            <button type="button" disabled={bootstrap.length === 0} onClick={forgetBootstrap}>
              Forget bootstrap
            </button>
            <button type="button" disabled={token.length === 0} onClick={forgetToken}>
              Forget token and clear results
            </button>
          </div>
        </form>
        {bootstrapHeld && bootstrap ? (
          <p aria-live="polite">
            Bootstrap value held in memory for this tab session so the approval step can reuse it.
            Use “Forget bootstrap” to clear it now.
          </p>
        ) : null}
        <p aria-live="polite">
          {token
            ? `Loaded token: principal ${loadedLabel} · ${formatTokenExpiry(tokenExpiresAt, now)}.`
            : "No token loaded yet."}
        </p>
        {token && loadedPrincipal && principal !== loadedPrincipal ? (
          <p aria-live="polite">
            {principal} is selected but not loaded yet — checks still run as {loadedPrincipal}{" "}
            until you get a token for {principal}.
          </p>
        ) : null}
        {tokenStatus ? <p aria-live="polite">{tokenStatus}</p> : null}
        {tokenError ? (
          <p className="error" role="alert">
            {tokenError}
          </p>
        ) : null}
        <p>
          Then run the authority checks below: <code>dev-user</code> for allowed, approval, and
          delegation; switch to <code>dev-restricted</code> or <code>dev-denied</code> for the
          denial check. Switching principals starts a fresh conversation automatically, and
          earlier result cards are dimmed as stale with the principal they ran as.
        </p>
      </section>
      <section aria-label="Authority checks">
        <h2>2. See authority decide</h2>
        <p>
          These guided checks run real tasks through the API with the token loaded above. Grants,
          different-principal approval, delegation, and verification are decided by the API — not
          the model, and not this page. The chat below is only the interaction surface; this panel
          is where authority is visible.
        </p>
        <p aria-live="polite">
          {token
            ? `Checks will run as ${loadedLabel} · token ${formatTokenExpiry(tokenExpiresAt, now)}.`
            : "Load a local dev token above to run the checks."}
        </p>
        {AUTHORITY_CHECKS.map((check) => {
          const card = authorityCards[check.id];
          const stale = card
            ? isCardStale(card, loadedPrincipal, token.length > 0) || tokenExpired
            : false;
          const delegationBlocked =
            check.id === "delegation" && loadedPrincipal === "dev-restricted";
          const wrongLoaded = token.length > 0 && wrongPrincipal(check, loadedPrincipal);
          const mcpBootstrapOnly = check.id === "mcp-fixture";
          return (
            <article key={check.id} className="authority-card">
              <h3>{check.title}</h3>
              <p>{check.guidance}</p>
              <button
                type="button"
                disabled={
                  authorityBusy.length > 0 ||
                  delegationBlocked ||
                  wrongLoaded ||
                  (mcpBootstrapOnly ? bootstrap.length === 0 : token.length === 0)
                }
                onClick={() => void runAuthorityCheck(check)}
              >
                {authorityBusy === check.id ? "Running…" : `Run: ${check.title}`}
              </button>
              {wrongLoaded && !delegationBlocked ? (
                <p role="alert">
                  This check must run as {check.requiredPrincipals.join(" or ")}, but the loaded
                  token is {loadedLabel}. Load the right principal above first; running it as the
                  wrong principal would prove the wrong thing.
                </p>
              ) : null}
              {mcpBootstrapOnly && bootstrap.length === 0 ? (
                <p role="alert">
                  This check needs only the bootstrap value above: it mints dev-registrar to
                  register the fixture tool, then switches the loaded token to dev-user.
                </p>
              ) : null}
              {delegationBlocked ? (
                <p role="alert">
                  You are loaded as dev-restricted, the principal this check delegates to. A
                  refusal then would only prove self-delegation is banned, not that the
                  control-plane permission is non-delegable. Load a dev-user token above first.
                </p>
              ) : null}
              {authorityErrors[check.id] ? (
                <p className="error" role="alert">
                  {authorityErrors[check.id]}
                </p>
              ) : null}
              {card ? (
                <div className={stale ? "stale" : undefined} aria-live="polite">
                  <p>
                    <strong>{card.decision}</strong>
                  </p>
                  <p>{card.ranAs}</p>
                  {stale ? (
                    <p className="stale-note">
                      Stale result — this ran as {card.ranAsPrincipal || "an unknown principal"}
                      {token
                        ? tokenExpired
                          ? ", and the loaded token has expired"
                          : `; the loaded token is now ${loadedLabel}`
                        : "; no token is currently loaded"}
                      . Re-run the check for a current result.
                    </p>
                  ) : null}
                  <p>{card.status}</p>
                  <p>{card.execution}</p>
                  <p>{card.verification}</p>
                  <details>
                    <summary>Detail</summary>
                    <pre>{card.detail}</pre>
                  </details>
                </div>
              ) : null}
              {check.id === "approval" && approvalNote ? (
                <p aria-live="polite">{approvalNote}</p>
              ) : null}
              {check.id === "approval" && approvalError ? (
                <p className="error" role="alert">
                  {approvalError}
                </p>
              ) : null}
              {check.id === "approval" && pendingApproval ? (
                <div aria-live="polite">
                  <p>
                    <strong>Pending approval — review before approving:</strong>
                  </p>
                  <pre>{approvalDetailLines(pendingApproval).join("\n")}</pre>
                </div>
              ) : null}
              {check.id === "approval" && pendingApprovalId ? (
                <form onSubmit={(event) => void approveAsApprover(event)}>
                  {bootstrapHeld && bootstrap ? (
                    <p>
                      Approving mints a dev-approver token with the bootstrap value held in
                      memory above. Forget it to enter a different one instead.
                    </p>
                  ) : (
                    <label>
                      Bootstrap value from your .env (to mint dev-approver; memory only, Enter
                      submits)
                      <input
                        type="password"
                        autoComplete="off"
                        value={bootstrap}
                        onChange={(event) => setBootstrap(event.target.value)}
                      />
                    </label>
                  )}
                  <div className="row">
                    <button
                      type="submit"
                      disabled={bootstrap.length === 0 || authorityBusy.length > 0}
                    >
                      Approve as dev-approver
                    </button>
                    {bootstrapHeld && bootstrap ? (
                      <button type="button" onClick={forgetBootstrap}>
                        Forget bootstrap
                      </button>
                    ) : null}
                  </div>
                </form>
              ) : null}
            </article>
          );
        })}
      </section>
      <form onSubmit={(event) => void submit(event)}>
        <h2>3. Send a message (interaction surface)</h2>
        <p>
          Before you send: this chat is only the interaction surface. With the default provider,
          replies are a <strong>deterministic mock echo</strong> — your message echoed back,
          labeled “[mock echo — N earlier turns in history]” (the mock’s raw <code>turns:N</code>{" "}
          prefix, where N is how many earlier turns it received, shown in plain words). That is
          not a real model answer and shows no grant decision. If you configured another
          provider, its reply is still advisory — use the authority checks above for decisions.
        </p>
        <details>
          <summary>Advanced: paste a bearer token instead</summary>
          <label>
            Bearer token (memory only; the canonical path mints it in step 1)
            <input
              type="password"
              autoComplete="off"
              placeholder="Mint a local dev token above — expires in 1 hour"
              value={token}
              onChange={(event) => saveToken(event.target.value)}
            />
          </label>
        </details>
        {token.length === 0 ? (
          <p>Send stays disabled until a token is loaded. That is default-deny, not a broken page.</p>
        ) : (
          <p aria-live="polite">
            Sending as {loadedLabel} · token {formatTokenExpiry(tokenExpiresAt, now)}.
          </p>
        )}
        <label>
          Message
          <textarea value={text} onChange={(event) => setText(event.target.value)} rows={4} />
        </label>
        <label>
          Images
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            multiple
            onChange={(event) => {
              previewUrls.current.forEach((url) => URL.revokeObjectURL(url));
              const files = Array.from(event.target.files ?? []);
              previewUrls.current = files.map((file) => URL.createObjectURL(file));
              setImages(files);
            }}
          />
        </label>
        <div className="previews">
          {previewUrls.current.map((url) => (
            <img key={url} alt="" src={url} />
          ))}
        </div>
        <label>
          Audio file
          <input
            type="file"
            accept="audio/wav,audio/mpeg,audio/webm"
            onChange={(event) => setAudio(event.target.files?.[0] ?? null)}
          />
        </label>
        <div className="row">
          <button type="button" onClick={() => void toggleRecording()}>
            {recordState === "recording" ? "Stop recording" : "Record audio"}
          </button>
          <span>{recording}. Recordings are converted to mono WAV. WebM is not uploaded.</span>
          <label>
            <input
              type="checkbox"
              checked={wantAudio}
              onChange={(event) => setWantAudio(event.target.checked)}
            />
            Request spoken reply
          </label>
          <button type="button" onClick={startNewConversation}>
            New conversation
          </button>
          <button type="submit" disabled={busy || token.length === 0}>
            {busy ? "Sending" : "Send"}
          </button>
        </div>
        {chatError ? (
          <p className="error" role="alert">
            {chatError}
          </p>
        ) : null}
      </form>
      {historyError ? (
        <p className="error" role="alert">
          {historyError}
        </p>
      ) : null}
      {turns.length > 0 ? (
        <section aria-label="Conversation">
          <h2>Conversation</h2>
          <ol>
            {turns.map((turn, index) => (
              <li key={`${turn.role}-${index}`}>
                {turn.role === "user" ? "You" : "Apex reply"}: {turn.text}
              </li>
            ))}
          </ol>
        </section>
      ) : null}
      {transcript ? (
        <section>
          <h2>Transcript</h2>
          <pre>{transcript}</pre>
        </section>
      ) : null}
      {answer ? (
        <section>
          <h2>Response</h2>
          {providerInfo ? <p>{providerInfo}</p> : null}
          {duplicateAnswer ? (
            <p aria-live="polite">The latest reply is shown in the conversation above.</p>
          ) : (
            <pre>{answer}</pre>
          )}
          {speechError ? (
            <p role="alert">Speech was not generated: {speechError}</p>
          ) : null}
          {audioUrl ? <audio controls src={audioUrl} /> : null}
        </section>
      ) : null}
    </main>
  );
}
