"""Remote MCP over the SDK's Streamable HTTP transport. Discovery is not permission."""

from __future__ import annotations

import asyncio
import os
import ssl
import threading
import time
from typing import Any
from urllib.parse import urlsplit

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from apex.config import Settings
from apex.errors import DomainError
from apex.netpolicy import (
    Resolver,
    assert_safe_addresses,
    resolve_host,
    validate_remote_url,
)
from apex.persistence.models import McpServerRecord
from apex.secrets import resolve_configured_secret

_SLOTS = threading.BoundedSemaphore(4)
MCP_MAX_REDIRECTS = 0
_TOOL_CALL = b"tools/call"


class _ToolDispatch:
    """Whether the tools/call request was handed to the network."""

    def __init__(self) -> None:
        self.sent = False
        self.failure: DomainError | None = None


def list_remote_tools(server: McpServerRecord, settings: Settings) -> list[dict[str, Any]]:
    """List tools on a registered remote server. The result is not executable."""
    if server.transport != "http" or not server.endpoint:
        raise DomainError("unsupported_server", "The MCP server has no remote endpoint.")
    return _run(
        server.endpoint,
        server.credential_ref,
        settings,
        _list,
    )


def invoke_remote_tool(
    *,
    endpoint: str,
    credential_ref: str | None,
    tool_name: str,
    arguments: dict[str, Any],
    timeout_seconds: float,
    settings: Settings,
    resolver: Resolver | None = None,
) -> dict[str, Any]:
    """Call one remote tool. The caller is the execution engine, not the remote server."""

    async def _call(client: Client) -> dict[str, Any]:
        result = await client.call_tool(
            tool_name,
            arguments,
            read_timeout_seconds=timeout_seconds,
        )
        return _structured(result)

    return _run(
        endpoint,
        credential_ref,
        settings,
        _call,
        resolver=resolver,
        timeout_seconds=timeout_seconds,
    )


def _run(
    endpoint: str,
    credential_ref: str | None,
    settings: Settings,
    operation: Any,
    resolver: Resolver | None = None,
    timeout_seconds: float | None = None,
) -> Any:
    if not _SLOTS.acquire(blocking=False):
        raise DomainError("capability_unavailable", "The MCP connection limit has been reached.")
    dispatch = _ToolDispatch()
    try:
        return asyncio.run(
            _session(
                endpoint,
                credential_ref,
                settings,
                operation,
                resolver,
                dispatch,
                timeout_seconds,
            )
        )
    except DomainError as exc:
        # The SDK reads the HTTP response on another task. A DomainError raised
        # there is not the exception that surfaces here, so the transport stores
        # it. Tool-result checks raise on this task and only need the flag.
        # An unset flag would report a possible write as a confirmed failure.
        chosen = _with_dispatch(exc, dispatch)
        if chosen is not exc:
            raise chosen from exc
        raise
    except Exception as exc:
        # The MCP client runs the call in task groups. A DomainError raised
        # after tools/call, including a tool error result, arrives nested
        # inside ExceptionGroup. Unwrap it so its code and dispatch flag survive.
        found = dispatch.failure
        if found is None and dispatch.sent:
            found = _nested_domain_error(exc)
        if found is not None:
            raise _with_dispatch(found, dispatch) from exc
        raise _transport_error(exc, sent=dispatch.sent) from exc
    finally:
        _SLOTS.release()


def _nested_domain_error(exc: BaseException) -> DomainError | None:
    if isinstance(exc, DomainError):
        return exc
    for child in getattr(exc, "exceptions", ()):
        found = _nested_domain_error(child)
        if found is not None:
            return found
    cause = exc.__cause__
    if cause is not None:
        return _nested_domain_error(cause)
    return None


def _with_dispatch(exc: DomainError, dispatch: _ToolDispatch) -> DomainError:
    """Keep the original code and attach the tools/call handoff when it happened."""
    chosen = dispatch.failure or exc
    if dispatch.sent and chosen.dispatched is not True:
        chosen.dispatched = True
    return chosen


def _transport_error(exc: Exception, *, sent: bool) -> DomainError:
    """Classify a transport failure by whether the tool request was sent.

    Connection, pool, and TLS failures before tools/call are definitive.
    After that request was handed to the network, every failure stays
    ambiguous, including a connection reset while reading the response or
    closing the session. The diagnostic code is kept. httpx retries are
    disabled on the pinned transport, and this function does not call again.
    """
    timed_out = isinstance(exc, httpx2.TimeoutException)
    code = "endpoint_timeout" if timed_out else "capability_unavailable"
    if sent:
        return DomainError(
            code,
            "The remote tool request was sent and the outcome was not confirmed.",
            dispatched=True,
        )
    if isinstance(exc, httpx2.TimeoutException):
        return DomainError(
            "endpoint_timeout",
            "The endpoint did not respond in time.",
            dispatched=False,
        )
    return DomainError(
        "capability_unavailable",
        "The MCP server did not complete the call.",
        dispatched=False,
    )


def _client_timeout(settings: Settings, timeout_seconds: float | None) -> httpx2.Timeout:
    """Keep the TCP handshake inside the capability budget.

    The execution watchdog uses that same budget. A refusal that arrives after
    the watchdog has fired is recorded as possibly sent, even though tools/call
    never left the client. Connect uses half the budget, and at most the
    configured MCP timeout, so a closed port stays a pre-dispatch failure.
    """
    limit = settings.mcp_timeout_seconds
    if timeout_seconds is None:
        return httpx2.Timeout(limit)
    connect = min(limit, max(0.05, timeout_seconds / 2))
    return httpx2.Timeout(limit, connect=connect)


async def _session(
    endpoint: str,
    credential_ref: str | None,
    settings: Settings,
    operation: Any,
    resolver: Resolver | None,
    dispatch: _ToolDispatch,
    timeout_seconds: float | None = None,
) -> Any:
    url = validate_remote_url(
        endpoint,
        settings,
        allow_local_fixture=settings.mcp_allow_local_fixture,
        resolver=resolver,
    )
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    local = settings.mcp_allow_local_fixture and settings.environment in {"development", "test"}
    addresses = resolve_host(host, port, resolver)
    assert_safe_addresses(addresses, allow_loopback=local)
    headers: dict[str, str] = {}
    if credential_ref:
        headers["Authorization"] = f"Bearer {resolve_configured_secret(credential_ref, settings)}"
    timeout = _client_timeout(settings, timeout_seconds)
    transport = _PinnedTransport(
        host=host,
        port=port,
        addresses=addresses,
        allow_loopback=local,
        max_bytes=settings.mcp_max_bytes,
        resolver=resolver,
        verify=_verify(settings),
        dispatch=dispatch,
        read_deadline_seconds=settings.mcp_timeout_seconds + (timeout_seconds or 0),
    )
    async with httpx2.AsyncClient(
        transport=transport,
        timeout=timeout,
        follow_redirects=False,
        max_redirects=MCP_MAX_REDIRECTS,
        headers=headers,
        trust_env=False,
        limits=httpx2.Limits(max_connections=4, max_keepalive_connections=2),
    ) as http:
        if http.trust_env or http.max_redirects != MCP_MAX_REDIRECTS:
            raise DomainError("endpoint_rejected", "The MCP client boundary is not active.")
        async with Client(
            streamable_http_client(
                url,
                http_client=http,
                max_sse_event_size=settings.mcp_max_bytes,
            )
        ) as client:
            # Total session deadline (initialize + operation), not just
            # per-request timeouts: a slow-drip server cannot hold the
            # execution slot indefinitely.
            total = settings.mcp_timeout_seconds + (timeout_seconds or 0)
            try:
                async with asyncio.timeout(total):
                    return await operation(client)
            except TimeoutError as exc:
                raise DomainError(
                    "endpoint_timeout",
                    "The MCP session did not complete in time.",
                    dispatched=True if dispatch.sent else False,
                ) from exc


async def _list(client: Client) -> list[dict[str, Any]]:
    listed = await client.list_tools()
    described: list[dict[str, Any]] = []
    for tool in getattr(listed, "tools", []):
        schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None) or {}
        described.append(
            {
                "name": str(tool.name),
                "description": str(getattr(tool, "description", "") or ""),
                "input_schema": schema if isinstance(schema, dict) else {},
            }
        )
    return described


def _structured(result: Any) -> dict[str, Any]:
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        raise DomainError("capability_failed", "The MCP tool reported an error.")
    structured = getattr(result, "structured_content", None)
    if structured is None:
        structured = getattr(result, "structuredContent", None)
    if (
        isinstance(structured, dict)
        and set(structured) == {"result"}
        and isinstance(structured["result"], dict)
    ):
        return structured["result"]
    if isinstance(structured, dict):
        return structured
    raise DomainError("invalid_output", "The MCP tool did not return a structured object.")


def _request_body(request: httpx2.Request) -> bytes:
    try:
        return bytes(request.content)
    except Exception:
        return b""


def _verify(settings: Settings) -> ssl.SSLContext | bool:
    if settings.environment == "production":
        return True
    path = os.environ.get("APEX_MCP_CA_FILE", "")
    if not path:
        return True
    return ssl.create_default_context(cafile=path)


class _PinnedTransport(httpx2.AsyncBaseTransport):
    """Connect only to the addresses validated for this request, and reject a later change."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        addresses: list[str],
        allow_loopback: bool,
        max_bytes: int,
        resolver: Resolver | None,
        verify: ssl.SSLContext | bool,
        dispatch: _ToolDispatch | None = None,
        inner: httpx2.AsyncBaseTransport | None = None,
        read_deadline_seconds: float = 30.0,
    ) -> None:
        self._host = host
        self._port = port
        self._addresses = list(addresses)
        self._allow_loopback = allow_loopback
        self._max_bytes = max_bytes
        self._resolver = resolver
        self._dispatch = dispatch or _ToolDispatch()
        self._read_deadline = read_deadline_seconds
        self._inner = inner or httpx2.AsyncHTTPTransport(verify=verify, retries=0)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        requested = request.url.host
        if requested not in {self._host, *self._addresses}:
            raise DomainError("endpoint_rejected", "The endpoint redirected the request.")
        current = resolve_host(self._host, self._port, self._resolver)
        assert_safe_addresses(current, allow_loopback=self._allow_loopback)
        if set(current) != set(self._addresses):
            raise DomainError(
                "endpoint_rejected", "The endpoint address changed during the request."
            )
        body = _request_body(request)
        tool_call = request.method == "POST" and _TOOL_CALL in body
        pinned = httpx2.Request(
            request.method,
            request.url.copy_with(host=current[0]),
            headers=request.headers,
            content=body,
            extensions={**request.extensions, "sni_hostname": self._host},
        )
        try:
            response = await self._inner.handle_async_request(pinned)
        except (httpx2.ConnectTimeout, httpx2.ConnectError, httpx2.PoolTimeout):
            raise
        except Exception:
            if tool_call:
                self._dispatch.sent = True
            raise
        if tool_call:
            self._dispatch.sent = True
        media = response.headers.get("content-type", "")
        if media.startswith("text/html") or media.startswith("image/"):
            await response.aclose()
            raise self._response_rejected(
                tool_call, "The endpoint returned an unexpected response."
            )
        declared = response.headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > self._max_bytes:
                    await response.aclose()
                    raise self._response_rejected(tool_call, "The endpoint response is too large.")
            except ValueError:
                pass
        # Stream with a hard cap and a total read deadline instead of
        # buffering an unbounded body and checking its size afterwards.
        chunks: list[bytes] = []
        total = 0
        deadline = time.monotonic() + self._read_deadline
        try:
            async for chunk in response.aiter_bytes():
                if time.monotonic() > deadline:
                    raise self._response_rejected(tool_call, "The endpoint response took too long.")
                total += len(chunk)
                if total > self._max_bytes:
                    raise self._response_rejected(tool_call, "The endpoint response is too large.")
                chunks.append(chunk)
        finally:
            await response.aclose()
        return httpx2.Response(
            status_code=response.status_code,
            headers=response.headers,
            content=b"".join(chunks),
            request=request,
        )

    def _response_rejected(self, tool_call: bool, message: str) -> DomainError:
        """A response check failed. A tools/call may already have been applied."""
        exc = DomainError("endpoint_rejected", message, dispatched=True if tool_call else None)
        if tool_call:
            self._dispatch.sent = True
            self._dispatch.failure = exc
        return exc

    async def aclose(self) -> None:
        await self._inner.aclose()
