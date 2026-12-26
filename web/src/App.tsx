import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  AUTHORITY_CHECKS,
  DEV_PRINCIPALS,
  authorityTaskBody,
  delegationBody,
  summarizeRefusal,
  summarizeTask,
  claimSubmit,
  devTokenBody,
  interactionBody,
  keepConversation,
  readError,
  responseText,
  tokenFromResponse,
  turnsFromConversation,
  type AuthorityCard,
  type AuthorityCheck,
  type ConversationTurn,
  type TaskResponse,
  type InputPart,
} from "./api";
import { recordingToWav } from "./wav";

const apiBase = import.meta.env.VITE_API_BASE || "http://127.0.0.1:8000";

export function App() {
  const [token, setToken] = useState(sessionStorage.getItem("apex-token") ?? "");
  const [text, setText] = useState("");
  const [images, setImages] = useState<File[]>([]);
  const [audio, setAudio] = useState<File | null>(null);
  const [recordState, setRecordState] = useState("idle");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [transcript, setTranscript] = useState("");
  const [answer, setAnswer] = useState("");
  const [speechError, setSpeechError] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const [wantAudio, setWantAudio] = useState(false);
  const [conversationId, setConversationId] = useState(
    sessionStorage.getItem("apex-conversation") ?? "",
  );
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [bootstrap, setBootstrap] = useState("");
  const [principal, setPrincipal] = useState<string>("dev-user");
  const [tokenStatus, setTokenStatus] = useState("");
  const [providerInfo, setProviderInfo] = useState("");
  const [authorityCards, setAuthorityCards] = useState<Record<string, AuthorityCard>>({});
  const [authorityBusy, setAuthorityBusy] = useState("");
  const [pendingApprovalId, setPendingApprovalId] = useState("");
  const [approvalBootstrap, setApprovalBootstrap] = useState("");
  const [approvalNote, setApprovalNote] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const spokenUrl = useRef("");
  const previewUrls = useRef<string[]>([]);
  const sending = useRef(false);

  function saveToken(value: string) {
    if (value !== token) {
      // A conversation belongs to one principal. Switching tokens starts a
      // fresh conversation instead of hitting "conversation not found".
      rememberConversation("");
      setTurns([]);
      setHistoryError("");
      setAnswer("");
      setTranscript("");
    }
    setToken(value);
    sessionStorage.setItem("apex-token", value);
  }

  async function getDevToken() {
    setTokenStatus("");
    setError("");
    try {
      const response = await fetch(`${apiBase}/v1/dev/tokens`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Apex-Dev-Bootstrap": bootstrap,
        },
        body: JSON.stringify(devTokenBody(principal)),
      });
      if (!response.ok) {
        throw new Error(await readError(response));
      }
      const payload = (await response.json()) as { access_token?: string };
      const minted = tokenFromResponse(payload);
      if (!minted) {
        throw new Error("The API did not return a token.");
      }
      saveToken(minted);
      setBootstrap("");
      setTokenStatus(
        `Local dev token for ${principal} loaded. It expires in 1 hour; get a fresh one here when it does.`,
      );
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Could not mint a local dev token. Is the API running on loopback?",
      );
    }
  }

  function rememberConversation(value: string) {
    setConversationId(value);
    if (value) {
      sessionStorage.setItem("apex-conversation", value);
    } else {
      sessionStorage.removeItem("apex-conversation");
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
    rememberConversation("");
    setTurns([]);
    setHistoryError("");
    setError("");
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
  }, [conversationId, token]);


  async function postAuthority(path: string, bearer: string, body: Record<string, unknown>) {
    return fetch(`${apiBase}${path}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${bearer}`, "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  async function runAuthorityCheck(check: AuthorityCheck) {
    setAuthorityBusy(check.id);
    setError("");
    try {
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
      const card = summarizeTask(task);
      if (check.id === "approval" && task.status === "awaiting_approval") {
        const approval = task.approvals?.find((item) => item.status === "pending");
        if (approval) {
          setPendingApprovalId(approval.id);
          const self = await postAuthority(`/v1/approvals/${approval.id}/decision`, token, {
            decision: "approved",
            reason: "Approving my own export from the authority panel.",
          });
          const selfBody = (await self.json().catch(() => ({}))) as {
            error?: string;
            message?: string;
          };
          setApprovalNote(
            self.ok
              ? "Self-approval unexpectedly succeeded."
              : `Self-approval refused (HTTP ${self.status} ${selfBody.error ?? ""}): ${selfBody.message ?? "the requester cannot approve their own operation."} Enter the bootstrap value below to approve as dev-approver.`,
          );
        }
      }
      setAuthorityCards((cards) => ({ ...cards, [check.id]: card }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The authority check failed.");
    } finally {
      setAuthorityBusy("");
    }
  }

  async function approveAsApprover() {
    if (!pendingApprovalId) {
      return;
    }
    setAuthorityBusy("approval-decision");
    setError("");
    try {
      const mint = await fetch(`${apiBase}/v1/dev/tokens`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Apex-Dev-Bootstrap": approvalBootstrap,
        },
        body: JSON.stringify(devTokenBody("dev-approver")),
      });
      if (!mint.ok) {
        throw new Error(await readError(mint));
      }
      const approverToken = tokenFromResponse(
        (await mint.json()) as { access_token?: string },
      );
      setApprovalBootstrap("");
      const decision = await postAuthority(
        `/v1/approvals/${pendingApprovalId}/decision`,
        approverToken,
        {
          decision: "approved",
          reason: "The archive label and source text were reviewed in the authority panel.",
        },
      );
      if (!decision.ok) {
        throw new Error(await readError(decision));
      }
      const task = (await decision.json()) as TaskResponse;
      setAuthorityCards((cards) => ({ ...cards, approval: summarizeTask(task) }));
      setApprovalNote("Approved by dev-approver, a different principal. The task completed.");
      setPendingApprovalId("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Approval failed.");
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
          setError(caught instanceof Error ? caught.message : "The recording could not be converted."),
      );
    };
    media.start();
    recorder.current = media;
    setRecordState("recording");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!claimSubmit(sending)) {
      return;
    }
    setBusy(true);
    setError("");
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
        rememberConversation(keepConversation(conversationId, true));
        throw new Error(await readError(response));
      }
      const body = (await response.json()) as Parameters<typeof responseText>[0];
      const parsed = responseText(body);
      rememberConversation(body.conversation_id);
      await loadHistory(body.conversation_id);
      setTranscript(parsed.transcript);
      setAnswer(parsed.answer);
      setProviderInfo(
        body.provider
          ? `Provider: ${body.provider}${body.model ? ` · Model: ${body.model}` : ""}. Model output is advisory; grants, approval, and verification are enforced by the API, not the model.`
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
      setError(caught instanceof Error ? caught.message : "The request failed.");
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

  return (
    <main>
      <h1>Apex</h1>
      <p>
        Models propose, authority decides. Text, images, and audio use the same Apex API, where
        grants, approval by a different principal, and deterministic verification are enforced
        outside the model. The default provider is a deterministic mock.
      </p>
      <section aria-label="Local dev token">
        <h2>1. Get your local dev token</h2>
        <p>
          There is no account and no provided token: your own local API mints one. Enter the{" "}
          <code>APEX_DEV_TOKEN_BOOTSTRAP</code> value from your <code>.env</code>, pick a seeded
          principal, and load a token. It stays on loopback, is never stored here, and expires in
          1 hour. Prefer the terminal? The quickstart in <code>docs/development.md</code> shows
          the equivalent curl, or run <code>uv run python scripts/apex_demo.py</code>.
        </p>
        <label>
          Bootstrap value from your .env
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
          <button type="button" disabled={bootstrap.length === 0} onClick={() => void getDevToken()}>
            Get local dev token
          </button>
          {tokenStatus ? <span>{tokenStatus}</span> : null}
        </div>
        <p>
          Then run the authority checks below: <code>dev-user</code> for allowed, approval, and
          delegation; switch to <code>dev-restricted</code> or <code>dev-denied</code> for the
          denial check. Switching principals starts a fresh conversation automatically.
        </p>
      </section>
      <section aria-label="Authority checks">
        <h2>2. See authority decide</h2>
        <p>
          These guided checks run real tasks through the API with the token loaded above. Grants,
          approval, delegation, and verification are decided by the API — not the model, and not
          this page. The chat below is only the interaction surface; this panel is where authority
          is visible.
        </p>
        {AUTHORITY_CHECKS.map((check) => {
          const card = authorityCards[check.id];
          return (
            <article key={check.id} className="authority-card">
              <h3>{check.title}</h3>
              <p>{check.guidance}</p>
              <button
                type="button"
                disabled={token.length === 0 || authorityBusy.length > 0}
                onClick={() => void runAuthorityCheck(check)}
              >
                {authorityBusy === check.id ? "Running…" : `Run: ${check.title}`}
              </button>
              {card ? (
                <div>
                  <p>
                    <strong>{card.decision}</strong>
                  </p>
                  <p>{card.status}</p>
                  <p>{card.execution}</p>
                  <p>{card.verification}</p>
                  <details>
                    <summary>Detail</summary>
                    <pre>{card.detail}</pre>
                  </details>
                </div>
              ) : null}
              {check.id === "approval" && approvalNote ? <p>{approvalNote}</p> : null}
              {check.id === "approval" && pendingApprovalId ? (
                <div className="row">
                  <label>
                    Bootstrap value from your .env (to mint dev-approver)
                    <input
                      type="password"
                      autoComplete="off"
                      value={approvalBootstrap}
                      onChange={(event) => setApprovalBootstrap(event.target.value)}
                    />
                  </label>
                  <button
                    type="button"
                    disabled={approvalBootstrap.length === 0 || authorityBusy.length > 0}
                    onClick={() => void approveAsApprover()}
                  >
                    Approve as dev-approver
                  </button>
                </div>
              ) : null}
            </article>
          );
        })}
        {token.length === 0 ? <p>Load a local dev token above to run the checks.</p> : null}
      </section>
      <form onSubmit={(event) => void submit(event)}>
        <h2>3. Send a message (interaction surface)</h2>
        <p>
          Chat replies come from the provider (deterministic mock by default) and do not by
          themselves show grant decisions — use the authority checks above for that.
        </p>
        <label>
          Bearer token (loaded above, or paste one minted by the quickstart curl)
          <input
            type="password"
            autoComplete="off"
            placeholder="Mint a local dev token above — expires in 1 hour"
            value={token}
            onChange={(event) => saveToken(event.target.value)}
          />
        </label>
        {token.length === 0 ? (
          <p>Send stays disabled until a token is loaded. That is default-deny, not a broken page.</p>
        ) : null}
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
      </form>
      {historyError ? <p className="error">{historyError}</p> : null}
      {turns.length > 0 ? (
        <ol>
          {turns.map((turn, index) => (
            <li key={`${turn.role}-${index}`}>
              {turn.role === "user" ? "You" : "Apex"}: {turn.text}
            </li>
          ))}
        </ol>
      ) : null}
      {error ? <p className="error">{error}</p> : null}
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
          <pre>{answer}</pre>
          {speechError ? <p>Speech was not generated: {speechError}</p> : null}
          {audioUrl ? <audio controls src={audioUrl} /> : null}
        </section>
      ) : null}
    </main>
  );
}
