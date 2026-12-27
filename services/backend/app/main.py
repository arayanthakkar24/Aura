"""FastAPI application factory for Aura's loopback-only local backend."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.schemas import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    AuditListResponse,
    ChatCancelRequest,
    ChatCancelResponse,
    ChatRequest,
    ChatResponse,
    ConversationHistoryResponse,
    ConversationListResponse,
    ConversationSummary,
    CreateConversationRequest,
    HealthResponse,
    PendingApprovalsResponse,
    SettingsSummaryResponse,
    SystemStatusResponse,
    ToolListResponse,
    ToolProposalRequest,
    ToolProposalResponse,
    WindowSurface,
)
from app.approval.manager import (
    ApprovalManager,
    InMemoryProposalStore,
    ProposalStore,
    SQLiteProposalStore,
)
from app.audit.logger import AuditLogger, InMemoryAuditLogger, SQLiteAuditLogger
from app.core.auth import is_valid_server_token
from app.core.config import AuraSettings
from app.core.middleware import (
    DEFAULT_ALLOWED_HOSTS,
    DEFAULT_ALLOWED_ORIGINS,
    AuraSecurityMiddleware,
)
from app.db.repository import (
    ConversationRepository,
    InMemoryConversationRepository,
    SQLiteConversationRepository,
)
from app.policy.engine import PolicyEngine
from app.providers.mock import (
    BaseLLMProvider,
    MockProvider,
    ModelUnavailableError,
    ProviderError,
    ProviderOfflineError,
    ProviderTimeoutError,
    RawToolCall,
)
from app.providers.ollama import OllamaProvider
from app.tools.builtins import build_default_registry
from app.tools.registry import ToolExecutionContext, ToolRegistry
from app.voice.contracts import (
    SapiSpeakRequest,
    SapiSpeakResponse,
    VadProcessRequest,
    VadProcessResponse,
    VoiceDeviceListResponse,
    VoiceSelectDeviceRequest,
    VoiceStatusResponse,
)
from app.voice.conversation_engine import VoiceConversationEngine, VoiceConversationStatus
from app.voice.errors import (
    AudioBufferOverflowError,
    DeviceDisconnectedError,
    MicrophonePermissionDeniedError,
    SapiUnavailableError,
    VadUnavailableError,
    VoiceError,
)
from app.voice.manager import VoiceManager
from app.voice.stt_config import SttLanguage
from app.voice.stt_engine import SttCancelledError, SttUnavailableError
from app.voice.stt_pipeline import SttPipeline
from app.voice.stt_session import (
    SttChunkRequest,
    SttChunkResponse,
    SttStatusResponse,
    SttTranscribeRequest,
    SttTranscribeResponse,
)
from app.voice.tts_config import TtsPreferences, TtsSpeakRequest, TtsStatusResponse
from app.voice.tts_engine import TtsUnavailableError
from app.voice.tts_manager import TtsManager
from app.voice.wake_word import (
    SherpaKwsWakeWordEngine,
    WakeWordConfig,
    WakeWordStatusResponse,
    WakeWordUnavailableError,
)

logger = logging.getLogger(__name__)


def create_app(
    *,
    session_token: str,
    settings: AuraSettings | None = None,
    provider: BaseLLMProvider | None = None,
    repository: ConversationRepository | None = None,
    tool_registry: ToolRegistry | None = None,
    audit_logger: AuditLogger | None = None,
    proposal_store: ProposalStore | None = None,
    voice_manager: VoiceManager | None = None,
    stt_pipeline: SttPipeline | None = None,
    tts_manager: TtsManager | None = None,
    wake_word_engine: SherpaKwsWakeWordEngine | None = None,
    allowed_hosts: frozenset[str] = DEFAULT_ALLOWED_HOSTS,
    allowed_origins: frozenset[str] = DEFAULT_ALLOWED_ORIGINS,
) -> FastAPI:
    """Create the Aura FastAPI app. Refuses to start without a strong session token."""
    if not is_valid_server_token(session_token):
        raise ValueError("Aura backend requires a session token of at least 32 characters.")

    cfg = settings or AuraSettings()
    llm = provider or MockProvider()
    # Default to ephemeral memory in isolated tests; live server.py injects SQLCipher repo.
    repo = repository or InMemoryConversationRepository()
    # Store only a one-way digest of the bearer token for session binding (never the raw token).
    session_id = hashlib.sha256(session_token.encode("utf-8")).hexdigest()

    registry = tool_registry or build_default_registry()
    policy = PolicyEngine()
    if isinstance(repo, SQLiteConversationRepository):
        audit = audit_logger or SQLiteAuditLogger(repo.conn, repo.lock)
        store = proposal_store or SQLiteProposalStore(repo.conn, repo.lock)
    else:
        audit = audit_logger or InMemoryAuditLogger()
        store = proposal_store or InMemoryProposalStore()

    tool_ctx = ToolExecutionContext(
        data_dir=str(cfg.data_dir),
        sandbox_dir=str(cfg.data_dir / "sandbox"),
        provider_name=llm.name,
        persistence_mode=repo.persistence_mode,
        encryption_active=(
            repo.persistence_mode == "sqlite" and repo.encryption_decision == "sqlcipher"
        ),
    )
    approval_manager = ApprovalManager(
        registry=registry,
        policy=policy,
        store=store,
        audit=audit,
        context=tool_ctx,
        session_id=session_id,
        ticket_ttl_seconds=cfg.ticket_ttl_seconds,
    )

    app = FastAPI(
        title="Aura Local Backend",
        version="0.2.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = cfg
    app.state.provider = llm
    app.state.repository = repo
    app.state.tool_registry = registry
    app.state.audit_logger = audit
    app.state.approval_manager = approval_manager
    vm = voice_manager or VoiceManager()
    app.state.voice_manager = vm
    stt = stt_pipeline or SttPipeline(voice_manager=vm)
    app.state.stt_pipeline = stt
    tts = tts_manager or TtsManager(repository=repo)
    app.state.tts_manager = tts
    voice_conv = VoiceConversationEngine(stt_pipeline=stt, tts_manager=tts)
    app.state.voice_conversation = voice_conv
    wake_word = wake_word_engine or SherpaKwsWakeWordEngine()
    app.state.wake_word = wake_word
    active_streams: dict[str, threading.Event] = {}
    streams_lock = threading.Lock()
    app.state.active_streams = active_streams

    def _route_untrusted_tool_calls(
        raw_calls: list[RawToolCall],
        *,
        conversation_id: str,
        surface: WindowSurface,
    ) -> list[ToolProposalResponse]:
        # Map Ollama-safe underscore names back to static registry IDs.
        alias_map = {d.tool_id.replace(".", "_"): d.tool_id for d in registry.list_descriptors()}
        fk_conv_id = conversation_id if repo.get_conversation(conversation_id) is not None else None
        routed: list[ToolProposalResponse] = []
        for tc in raw_calls[:5]:
            mapped_id = alias_map.get(tc.name, tc.name)
            try:
                routed.append(
                    approval_manager.propose(
                        tool_name=mapped_id,
                        arguments=tc.arguments,
                        surface=surface,
                        conversation_id=fk_conv_id,
                    )
                )
            except ValueError as exc:
                routed.append(
                    ToolProposalResponse(
                        status="blocked",
                        tool_name=mapped_id[:80],
                        risk_tier=3,
                        action_hash="",
                        reason=str(exc)[:200],
                    )
                )
        return routed

    def _ndjson_line(event: dict[str, Any]) -> bytes:
        return (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")

    app.add_middleware(
        AuraSecurityMiddleware,
        session_token=session_token,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )

    @app.exception_handler(Exception)
    async def safe_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled error on %s %s: %s", request.method, request.url.path, type(exc).__name__)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/status", response_model=SystemStatusResponse)
    async def status() -> SystemStatusResponse:
        pstat = await llm.check_status()
        return SystemStatusResponse(
            status="ok",
            provider=pstat.provider,
            provider_state=pstat.state,
            model_name=pstat.model,
            model_loaded=pstat.model_loaded,
            fallback_active=pstat.fallback_active,
            provider_detail=pstat.detail,
            local_mode=True,
            persistence_mode=repo.persistence_mode,
            encryption_decision=repo.encryption_decision,
            cloud_enabled=False,
            telemetry_enabled=False,
            allow_shell_exec=False,
        )

    @app.get("/api/settings", response_model=SettingsSummaryResponse)
    async def get_settings() -> SettingsSummaryResponse:
        return SettingsSummaryResponse(
            provider=llm.name,
            data_dir_planned=str(cfg.data_dir),
            persistence_mode=repo.persistence_mode,
            encryption_decision=repo.encryption_decision,
            cloud_enabled=False,
            telemetry_enabled=False,
            allow_shell_exec=False,
            loopback_only=True,
            auth_required=True,
        )

    @app.get("/api/conversations", response_model=ConversationListResponse)
    async def list_conversations(limit: int = Query(default=50, ge=1, le=200)) -> ConversationListResponse:
        return ConversationListResponse(conversations=repo.list_conversations(limit=limit))

    @app.post("/api/conversations", response_model=ConversationSummary)
    async def create_conversation(req: CreateConversationRequest) -> ConversationSummary:
        return repo.create_conversation(title=req.title)

    @app.get("/api/conversations/search", response_model=ConversationListResponse)
    async def search_conversations(
        q: str = Query(default="", max_length=200),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> ConversationListResponse:
        return ConversationListResponse(conversations=repo.search_conversations(q, limit=limit))

    @app.get("/api/conversations/{conversation_id}/messages", response_model=ConversationHistoryResponse)
    async def get_messages(
        conversation_id: str,
        limit: int = Query(default=200, ge=1, le=500),
    ) -> ConversationHistoryResponse:
        conv = repo.get_conversation(conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return ConversationHistoryResponse(
            conversation=conv,
            messages=repo.get_messages(conversation_id, limit=limit),
        )

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(req: ChatRequest) -> ChatResponse:
        prior = [(m.role, m.content) for m in repo.get_messages(req.conversation_id)]
        req_id = req.request_id or str(uuid.uuid4())
        cancel_ev = threading.Event()
        with streams_lock:
            active_streams[req_id] = cancel_ev

        parts: list[str] = []
        raw_calls: list[RawToolCall] = []
        try:
            if isinstance(llm, OllamaProvider):
                async for chunk in llm.stream_reply(
                    req.message, prior, cancel_event=cancel_ev, stream_id=req_id
                ):
                    if chunk.cancelled:
                        raise HTTPException(status_code=499, detail="Generation cancelled.")
                    if chunk.token:
                        parts.append(chunk.token)
                    if chunk.tool_calls:
                        raw_calls.extend(chunk.tool_calls)
            else:
                reply_text = await llm.generate_reply(req.message, prior)
                parts.append(reply_text)
        except ProviderTimeoutError as exc:
            raise HTTPException(status_code=504, detail=str(exc)) from None
        except (ProviderOfflineError, ModelUnavailableError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None
        finally:
            with streams_lock:
                active_streams.pop(req_id, None)

        final_reply = "".join(parts).strip()
        routed_proposals = (
            _route_untrusted_tool_calls(
                raw_calls, conversation_id=req.conversation_id, surface=req.surface
            )
            if raw_calls
            else []
        )
        if not final_reply and routed_proposals:
            final_reply = (
                f"Aura proposed {len(routed_proposals)} action(s) routed through the policy engine."
            )

        # Persist user + completed assistant message only AFTER generation succeeds (no partials).
        repo.add_message(req.conversation_id, "user", req.message, provider="user")
        assistant_msg = repo.add_message(
            req.conversation_id, "assistant", final_reply, provider=llm.name
        )
        # Optional auto-speak (OFF by default; zero feedback loop; ignores TTS unavailability).
        voice_conv.on_assistant_reply(assistant_msg.content, request_id=req_id)
        pending_ids = [p.approval_id for p in approval_manager.list_pending()]
        return ChatResponse(
            conversation_id=req.conversation_id,
            message_id=assistant_msg.id,
            reply=assistant_msg.content,
            provider=llm.name,
            pending_approval_ids=pending_ids,
            tool_proposals=routed_proposals,
        )

    @app.post("/api/chat/stream")
    async def chat_stream(req: ChatRequest) -> StreamingResponse:
        prior = [(m.role, m.content) for m in repo.get_messages(req.conversation_id)]
        req_id = req.request_id or str(uuid.uuid4())
        cancel_ev = threading.Event()
        with streams_lock:
            active_streams[req_id] = cancel_ev

        async def event_gen() -> AsyncIterator[bytes]:
            parts: list[str] = []
            raw_calls: list[RawToolCall] = []
            yield _ndjson_line(
                {
                    "request_id": req_id,
                    "type": "start",
                    "conversation_id": req.conversation_id,
                    "provider": llm.name,
                }
            )
            try:
                if isinstance(llm, OllamaProvider):
                    stream = llm.stream_reply(
                        req.message, prior, cancel_event=cancel_ev, stream_id=req_id
                    )
                else:
                    stream = llm.stream_reply(req.message, prior, cancel_event=cancel_ev)

                async for chunk in stream:
                    if chunk.cancelled or cancel_ev.is_set():
                        yield _ndjson_line({"request_id": req_id, "type": "cancelled"})
                        return
                    if chunk.token:
                        parts.append(chunk.token)
                        yield _ndjson_line(
                            {"request_id": req_id, "type": "token", "token": chunk.token}
                        )
                    if chunk.tool_calls:
                        raw_calls.extend(chunk.tool_calls)

                if cancel_ev.is_set():
                    yield _ndjson_line({"request_id": req_id, "type": "cancelled"})
                    return

                routed_proposals = (
                    _route_untrusted_tool_calls(
                        raw_calls, conversation_id=req.conversation_id, surface=req.surface
                    )
                    if raw_calls
                    else []
                )
                for tp in routed_proposals:
                    yield _ndjson_line(
                        {
                            "request_id": req_id,
                            "type": "tool_proposal",
                            "tool_proposal": tp.model_dump(),
                        }
                    )

                final_reply = "".join(parts).strip()
                if not final_reply and routed_proposals:
                    final_reply = (
                        f"Aura proposed {len(routed_proposals)} action(s) routed through policy."
                    )

                # Persist ONLY completed turns (never partial or cancelled generations).
                repo.add_message(req.conversation_id, "user", req.message, provider="user")
                assistant_msg = repo.add_message(
                    req.conversation_id, "assistant", final_reply, provider=llm.name
                )
                voice_conv.on_assistant_reply(assistant_msg.content, request_id=req_id)
                pending_ids = [p.approval_id for p in approval_manager.list_pending()]
                yield _ndjson_line(
                    {
                        "request_id": req_id,
                        "type": "done",
                        "conversation_id": req.conversation_id,
                        "message_id": assistant_msg.id,
                        "reply": assistant_msg.content,
                        "provider": llm.name,
                        "pending_approval_ids": pending_ids,
                    }
                )
            except ProviderTimeoutError as exc:
                yield _ndjson_line({"request_id": req_id, "type": "error", "error": str(exc)})
            except (ProviderOfflineError, ModelUnavailableError, ProviderError) as exc:
                yield _ndjson_line({"request_id": req_id, "type": "error", "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 — emit clean error event without leaking internals
                logger.error("Stream failure (%s): %s", req_id, type(exc).__name__)
                yield _ndjson_line(
                    {"request_id": req_id, "type": "error", "error": "Generation failed."}
                )
            finally:
                with streams_lock:
                    active_streams.pop(req_id, None)

        return StreamingResponse(event_gen(), media_type="application/x-ndjson")

    @app.post("/api/chat/cancel", response_model=ChatCancelResponse)
    async def cancel_chat(req: ChatCancelRequest) -> ChatCancelResponse:
        with streams_lock:
            ev = active_streams.get(req.request_id)
        if ev is None:
            return ChatCancelResponse(request_id=req.request_id, cancelled=False)
        ev.set()
        if isinstance(llm, OllamaProvider):
            llm.abort_socket(req.request_id)
        return ChatCancelResponse(request_id=req.request_id, cancelled=True)

    @app.get("/api/tools", response_model=ToolListResponse)
    async def list_tools() -> ToolListResponse:
        return ToolListResponse(tools=registry.list_descriptors())

    @app.post("/api/tools/propose", response_model=ToolProposalResponse)
    async def propose_tool(req: ToolProposalRequest) -> ToolProposalResponse:
        try:
            return approval_manager.propose(
                tool_name=req.tool_name,
                arguments=req.arguments,
                surface=req.surface,
                conversation_id=req.conversation_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.get("/api/approvals/pending", response_model=PendingApprovalsResponse)
    async def pending_approvals() -> PendingApprovalsResponse:
        return PendingApprovalsResponse(approvals=approval_manager.list_pending())

    @app.post("/api/approvals/decide", response_model=ApprovalDecisionResponse)
    async def decide_approval(req: ApprovalDecisionRequest) -> ApprovalDecisionResponse:
        try:
            return approval_manager.decide(
                approval_id=req.approval_id,
                decision=req.decision,
                action_hash=req.action_hash,
                surface=req.surface,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.get("/api/audit", response_model=AuditListResponse)
    async def list_audit_events(
        limit: int = Query(default=50, ge=1, le=100),
    ) -> AuditListResponse:
        return AuditListResponse(events=audit.list_recent(limit=limit))

    # --- Offline Voice Foundation (default disabled/muted; zero recording/STT/wake word) ---

    @app.get("/api/voice/status", response_model=VoiceStatusResponse)
    async def voice_status() -> VoiceStatusResponse:
        return vm.get_status()

    @app.get("/api/voice/devices", response_model=VoiceDeviceListResponse)
    async def voice_devices() -> VoiceDeviceListResponse:
        return vm.list_devices()

    @app.post("/api/voice/devices/input", response_model=VoiceStatusResponse)
    async def voice_select_input(req: VoiceSelectDeviceRequest) -> VoiceStatusResponse:
        try:
            return vm.select_input_device(req.device_id)
        except DeviceDisconnectedError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.post("/api/voice/devices/output", response_model=VoiceStatusResponse)
    async def voice_select_output(req: VoiceSelectDeviceRequest) -> VoiceStatusResponse:
        try:
            return vm.select_output_device(req.device_id)
        except DeviceDisconnectedError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.post("/api/voice/ptt/start", response_model=VoiceStatusResponse)
    async def voice_ptt_start() -> VoiceStatusResponse:
        try:
            return vm.start_ptt()
        except MicrophonePermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except DeviceDisconnectedError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.post("/api/voice/ptt/stop", response_model=VoiceStatusResponse)
    async def voice_ptt_stop() -> VoiceStatusResponse:
        return vm.stop_ptt()

    @app.post("/api/voice/mute", response_model=VoiceStatusResponse)
    async def voice_mute() -> VoiceStatusResponse:
        return vm.mute()

    @app.post("/api/voice/stop", response_model=VoiceStatusResponse)
    async def voice_stop() -> VoiceStatusResponse:
        return vm.cancel()

    @app.post("/api/voice/vad/process", response_model=VadProcessResponse)
    async def voice_vad_process(req: VadProcessRequest) -> VadProcessResponse:
        try:
            return vm.process_pcm_chunk(req.samples, req.sample_rate)
        except AudioBufferOverflowError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from None
        except VadUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except VoiceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/voice/sapi/speak", response_model=SapiSpeakResponse)
    async def voice_sapi_speak(req: SapiSpeakRequest) -> SapiSpeakResponse:
        try:
            voice_used = vm.speak_english(req.text, voice_name=req.voice_name)
            return SapiSpeakResponse(started=True, voice_name=voice_used)
        except SapiUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None

    @app.post("/api/voice/sapi/stop", response_model=VoiceStatusResponse)
    async def voice_sapi_stop() -> VoiceStatusResponse:
        vm.stop_speaking()
        return vm.get_status()

    # --- Offline Push-to-Talk STT (text preview only; never auto-sends or executes tools) ---

    @app.get("/api/voice/stt/status", response_model=SttStatusResponse)
    async def voice_stt_status() -> SttStatusResponse:
        return stt.get_status()

    @app.post("/api/voice/stt/language", response_model=SttStatusResponse)
    async def voice_stt_language(language: SttLanguage = "auto") -> SttStatusResponse:
        return stt.set_language(language)

    @app.post("/api/voice/stt/start", response_model=SttStatusResponse)
    async def voice_stt_start() -> SttStatusResponse:
        try:
            return stt.start_ptt()
        except MicrophonePermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from None
        except DeviceDisconnectedError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.post("/api/voice/stt/chunk", response_model=SttChunkResponse)
    async def voice_stt_chunk(req: SttChunkRequest) -> SttChunkResponse:
        try:
            return stt.push_audio_chunk(req.samples, req.sample_rate)
        except AudioBufferOverflowError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from None
        except VadUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except VoiceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/voice/stt/finish", response_model=SttTranscribeResponse)
    async def voice_stt_finish(req: SttTranscribeRequest) -> SttTranscribeResponse:
        try:
            return stt.finish_and_transcribe(language=req.language)
        except SttCancelledError as exc:
            raise HTTPException(status_code=499, detail=str(exc)) from None
        except SttUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except VoiceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/voice/stt/clear", response_model=SttStatusResponse)
    async def voice_stt_clear() -> SttStatusResponse:
        return stt.clear_transcript()

    @app.post("/api/voice/stt/cancel", response_model=SttStatusResponse)
    async def voice_stt_cancel() -> SttStatusResponse:
        return stt.cancel_or_mute()

    # --- Stage 4: Offline TTS (Kokoro adapter + Windows SAPI EN fallback; zero cloud) ---

    @app.get("/api/voice/tts/status", response_model=TtsStatusResponse)
    async def voice_tts_status() -> TtsStatusResponse:
        return tts.get_status()

    @app.post("/api/voice/tts/preferences", response_model=TtsStatusResponse)
    async def voice_tts_preferences(req: TtsPreferences) -> TtsStatusResponse:
        return tts.update_preferences(req)

    @app.post("/api/voice/tts/speak", response_model=TtsStatusResponse)
    async def voice_tts_speak(req: TtsSpeakRequest) -> TtsStatusResponse:
        try:
            tts.enqueue(req.text, voice=req.voice, speed=req.speed, volume=req.volume)
            return tts.get_status()
        except TtsUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None

    @app.post("/api/voice/tts/stop", response_model=TtsStatusResponse)
    async def voice_tts_stop() -> TtsStatusResponse:
        return tts.stop()

    # --- Stage 5: Two-Way Voice Conversation Engine ---

    @app.get("/api/voice/conversation/status", response_model=VoiceConversationStatus)
    async def voice_conv_status() -> VoiceConversationStatus:
        return voice_conv.get_status()

    @app.post("/api/voice/conversation/start", response_model=VoiceConversationStatus)
    async def voice_conv_start() -> VoiceConversationStatus:
        return voice_conv.start_session()

    @app.post("/api/voice/conversation/interrupt", response_model=VoiceConversationStatus)
    async def voice_conv_interrupt() -> VoiceConversationStatus:
        # Barge-in: also cancel any active LLM stream.
        with streams_lock:
            for sid, ev in list(active_streams.items()):
                ev.set()
                if isinstance(llm, OllamaProvider):
                    llm.abort_socket(sid)
        return voice_conv.interrupt()

    @app.post("/api/voice/conversation/end", response_model=VoiceConversationStatus)
    async def voice_conv_end() -> VoiceConversationStatus:
        return voice_conv.end_session()

    # --- Stage 6: Optional Wake Word ('Hey Aura', strictly OFF by default) ---

    @app.get("/api/voice/wake-word/status", response_model=WakeWordStatusResponse)
    async def voice_wake_status() -> WakeWordStatusResponse:
        return wake_word.get_status()

    @app.post("/api/voice/wake-word/configure", response_model=WakeWordStatusResponse)
    async def voice_wake_configure(req: WakeWordConfig) -> WakeWordStatusResponse:
        try:
            wake_word.enable(req)
            return wake_word.get_status()
        except WakeWordUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None

    @app.post("/api/voice/wake-word/disable", response_model=WakeWordStatusResponse)
    async def voice_wake_disable() -> WakeWordStatusResponse:
        wake_word.disable()
        return wake_word.get_status()

    return app
