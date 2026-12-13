import asyncio
import io
import json
import re
import unicodedata
import secrets
import sqlite3
import time
import wave
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

import base64
import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import analytics, auth
from .config import Settings
from .consent import issue, verifies
from .consent_verifier import classify as consent_class
from .conversation import converse
from .transaction_meaning import status_quo
from .language import message, speech_text
from .locale import ENGLISH_CUES, explicit_switch, resolve_locale
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import clock as clocks
from .meaning import provider_for
from .understanding import DEFAULT_PROVIDER, VOCABULARY, normalize
from .database import connection, initialize, menu, now
from .staff import attend as attend_staff, open_requests as open_staff_requests, resolve as resolve_staff
from .ordering import (OrderProblem, add, advance_interruption, cart, customer_cancel, dispatch_due, interrupt_hold,
                       invalidate, order_view, set_line, stop_hold, update_status, verify_allergy)
from . import device as devices
from .schemas import (AllergyDecision, CartAdd, CartChange, ConversationIn, DeviceChange, DeviceGesture, DeviceIn, ItemId, LanguageMode,
                      MenuChange, NewDish, RecordingIn, RestaurantSettings, SessionIn, SessionLanguage, StaffLogin, StaffSetup, StaffUserChange, StaffUserIn,
                      StatusChange, SynthesisIn)
from .sarvam import CloudAssistedSynthesis, SarvamClient, speech_factory
from . import languages as registry
from . import multilingual as lexicon
from .intelligence import Advisor, reasons as advisory_reasons
from .overlap import DEFAULT_THRESHOLD as OVERLAP_THRESHOLD, OUTSIDE_SECONDS, RECHECK_OUTSIDE_SECONDS, RECHECK_OVERLAP_CEILING
from .speech import LocalWhisper, SpeechProblem
from .synthesis import CachedSynthesis, LocalSynthesis
from . import inspector as inspection

log = logging.getLogger("uvicorn.error")
# Replies about the order itself: never reworded by a model in a language with hand-written replies (phrasable).
TRANSACTIONAL_INTENTS = frozenset({"ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM", "CLEAR_CART", "VIEW_CART",
                                   "GET_TOTAL", "CONFIRM_ORDER", "CANCEL_ORDER", "REQUEST_CONFIRMATION",
                                   "CANCEL_CONFIRMATION", "CALL_STAFF", "CHECK_ORDER_STATUS"})


def error(status, code, detail):
    return JSONResponse({"code": code, "detail": detail}, status_code=status)


class RequestLimit:
    def __init__(self, app, audio_limit):
        self.app, self.audio_limit = app, audio_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH", "PUT"}:
            return await self.app(scope, receive, send)
        limit = self.audio_limit + 16384 if scope["path"] in {"/api/v1/speech/transcribe", "/api/v1/device/turn"} else 16384
        header = dict(scope["headers"]).get(b"content-length")
        if header is not None and (not header.isdigit() or int(header) > limit):
            return await error(413, "too_large", "This request exceeds the size limit.")(scope, receive, send)
        size = 0

        async def bounded():
            nonlocal size
            incoming = await receive()
            size += len(incoming.get("body", b""))
            if size > limit:
                raise HTTPException(413, "This request exceeds the size limit.")
            return incoming

        await self.app(scope, bounded, send)


def wav_seconds(data):
    try:
        with wave.open(io.BytesIO(data)) as pcm:
            return pcm.getnframes() / pcm.getframerate()
    except (wave.Error, EOFError):
        return 0.0


def session_expired(session, hours):
    opened = datetime.fromisoformat(session["created_at"])
    return datetime.now(timezone.utc) - opened > timedelta(hours=hours)


def require_session(db, sid, hours=None):
    """A customer session is a capability: knowing its random id is what authorizes its cart and orders.
    Expired sessions behave exactly like unknown ones, so an old id reveals nothing."""
    session = db.execute("SELECT * FROM customer_sessions WHERE id=?", (sid,)).fetchone()
    if not session or (hours and session_expired(session, hours)):
        raise HTTPException(404, "Session could not be found.")
    return session


class Preview(Exception):
    """Raised at the end of a dry-run turn so its transaction rolls back; carries what local understanding made of it."""

    def __init__(self, result):
        super().__init__("preview")
        self.result = result


def create_app(settings=None, provider_factory=speech_factory, intent_provider=DEFAULT_PROVIDER, fallback_provider=None,
               clock=None, advisor=None):
    """``clock`` returns the current aware datetime (tests inject fixed instants; docs/RECOMMENDATIONS.md)."""
    settings = settings or Settings()
    if intent_provider is DEFAULT_PROVIDER and settings.meaning_model:
        intent_provider = provider_for(settings.meaning_model, DEFAULT_PROVIDER)
    if clock is None:
        # A rehearsal clock ("10:00" restaurant-local) is a development aid and never honoured in production.
        clock = (clocks.fixed_clock(settings.clock_override) if settings.clock_override and not settings.production
                 else clocks.system_clock)
    audio_limit = settings.max_mb * 1024 * 1024
    consent_secret = secrets.token_bytes(32)
    if advisor is None and settings.intelligence in {"selective", "enhanced"} and settings.sarvam_key:
        # Explicit configuration only (config.PROFILES): a key alone never turns this on.
        advisor = Advisor(SarvamClient(settings), settings.intelligence)
    # Intelligence Inspector (docs/INTELLIGENCE_INSPECTOR.md): administrator-only, off unless DINEFLOW_INSPECTOR=1
    # and never in production. In memory only; a failure there never reaches a customer turn (inspection.safely).
    inspector = inspection.Inspector(settings.inspector and not settings.production)

    def understood_or_why(transcript, language):
        """Improved hybrid routing: would DineFlow understand this transcript on its own? (None = yes.)"""
        from .understanding import propose
        if language not in registry.NATIVE:
            return None  # Cloud-assisted languages are interpreted by the advisor; the transcript stands.
        with connection(settings.database) as db:
            items = {i["id"]: i for i in menu(db)}
        from .understanding import doubtful_request
        if (doubt := doubtful_request(transcript, items)) is not None:
            return doubt
        proposal, problem = propose(transcript, language, items, set(), {}, None, intent_provider)
        if proposal.intent == "UNKNOWN_INTENT":
            return "not_understood"
        # A legitimately ambiguous request ("one dosa") is understood: the conversation will ask which one.
        last = getattr(intent_provider, "last", None)
        if getattr(intent_provider, "semantic", False) and last is not None and proposal.semantic_only \
                and last.confidence < 0.6:
            return "low_semantic_confidence"
        return None

    def cloud_ready():
        return advisor is not None and advisor.usable

    def enabled_languages(db):
        row = db.execute("SELECT languages FROM restaurant_settings WHERE restaurant_id=1").fetchone()
        chosen = registry.parse(row["languages"] if row and row["languages"] else settings.languages)
        return chosen if "en-IN" in chosen else ("en-IN", *chosen)

    @asynccontextmanager
    async def lifespan(app):
        initialize(settings.database)
        with connection(settings.database, write=True) as db:
            app.state.setup_code = auth.prepare(db, settings.demo_staff, settings.production)
        app.state.speech = provider_factory(settings)
        app.state.synthesis = LocalSynthesis(settings.piper_model, settings.threads, settings.piper_locale)
        if settings.tts_provider == "sarvam" and settings.sarvam_key:
            app.state.synthesis = CloudAssistedSynthesis(app.state.synthesis, settings)
        app.state.synthesis = CachedSynthesis(app.state.synthesis)  # Keyed by voice identity (synthesis.py).
        if hasattr(app.state.speech, "keyterms"):
            # Menu-aware cloud recognition: current English and regional dish names as context terms.
            def keyterms():
                with connection(settings.database) as db:
                    return [name[:64] for item in menu(db) if item["available"] for name in item["names"].values()]
            app.state.speech.keyterms = keyterms
        if hasattr(app.state.speech, "second_opinion"):
            app.state.speech.second_opinion = understood_or_why

            def offered_languages():
                with connection(settings.database) as db:
                    return registry.active(enabled_languages(db), cloud_ready())
            app.state.speech.languages = offered_languages
        if getattr(intent_provider, "semantic", False) and hasattr(intent_provider, "model"):
            # Encode the exemplars in the background so the first customer turn is not the slow one.
            app.state.meaning_warmup = asyncio.create_task(asyncio.to_thread(intent_provider.model.warm))
        await app.state.speech.start()
        dispatcher = asyncio.create_task(dispatch_loop())
        try:
            yield
        finally:
            dispatcher.cancel()
            if advisor is not None:
                await advisor.client.close()
            await app.state.speech.close()
            if hasattr(app.state.synthesis, "close"):
                await app.state.synthesis.close()

    async def dispatch_loop():
        """Place held orders whose stop window has passed, also after a restart (the deadline is in SQLite)."""
        while True:
            await asyncio.sleep(0.5)
            try:
                await run_in_threadpool(dispatch_now)
            except Exception:  # A transient database error must not end the loop; the next tick retries.
                pass

    def dispatch_now(sid=None):
        with connection(settings.database, write=True) as db:
            return dispatch_due(db, sid)

    app = FastAPI(title="DineFlow API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(RequestLimit, audio_limit=audio_limit)
    api = APIRouter(prefix="/api/v1")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request, exc):
        return error(exc.status_code, "too_large" if exc.status_code == 413 else f"http_{exc.status_code}", exc.detail)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, exc):
        fields = [".".join(str(part) for part in e["loc"]) for e in exc.errors()]
        return error(422, "invalid_input", "Check the following fields: " + ", ".join(fields))

    @app.exception_handler(SpeechProblem)
    async def speech_error(_request, exc):
        # Raised with the customer's language when it is known: cloud-assisted languages are localized here.
        detail, _ = await in_customer_language(str(exc), getattr(exc, "language", None))
        response = error(exc.status, exc.code, detail)
        if exc.extra:  # Requested diagnostics only (the consent report of a refused recording).
            response = JSONResponse({"code": exc.code, "detail": detail, **exc.extra}, status_code=exc.status)
        return response

    # --- Staff authentication (backend/app/auth.py, docs/SECURITY.md) ---------------------------------------

    throttle = auth.Throttle()

    def bearer(request):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        return token.strip() if scheme.lower() == "bearer" else ""

    def client_key(request):
        return request.client.host if request.client else "unknown"

    def staff_user(request):
        token = bearer(request)
        if token and settings.staff_token and hmac.compare_digest(token.encode(), settings.staff_token.encode()):
            return {"id": None, "username": "STAFF_TOKEN", "role": "admin", "demo": False, "via": "token"}
        via = "bearer" if token else "cookie"
        token = token or request.cookies.get(auth.COOKIE, "")
        if not token:
            return None
        with connection(settings.database) as db:
            user = auth.authenticate(db, token)
        return {**user, "via": via} if user else None

    def require(request, permission):
        """Backend enforcement of a staff permission. Hiding a control in the UI is never the protection."""
        user = staff_user(request)
        if user is None:
            raise HTTPException(401, "Staff sign-in is required.")
        if (user["via"] == "cookie" and request.method not in {"GET", "HEAD", "OPTIONS"}
                and request.headers.get("x-requested-with") != "dineflow"):
            raise HTTPException(403, "This request must come from the DineFlow staff screen.")
        if not auth.allowed(user, permission):
            raise HTTPException(403, "Your staff role does not allow this action.")
        return user

    def signed_in(response, token):
        response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_HOURS * 3600, httponly=True, samesite="strict",
                            secure=settings.secure_cookies, path="/")

    @api.get("/staff/setup")
    def setup_state(request: Request):
        with connection(settings.database) as db:
            required = request.app.state.setup_code is not None and not auth.users_exist(db)
        return {"required": required, "demo": settings.demo_staff and not settings.production}

    @api.post("/staff/setup", status_code=201)
    def setup(request: Request, body: StaffSetup):
        key = "setup:" + client_key(request)
        if throttle.blocked(key):
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
        code = request.app.state.setup_code
        with connection(settings.database, write=True) as db:
            if code is None or auth.users_exist(db):
                raise HTTPException(409, "An administrator already exists. Sign in instead.")
            if not hmac.compare_digest(body.setup_code.strip().upper().encode(), code.encode()):
                throttle.fail(key)
                raise HTTPException(403, "That setup code is not correct. It is printed in the server log.")
            try:
                auth.create_user(db, body.username, body.password, "admin")
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "That username is already taken.") from exc
            token, row = auth.login(db, body.username, body.password)
        request.app.state.setup_code = None
        throttle.clear(key)
        response = JSONResponse({"username": row["username"], "role": row["role"], "demo": False}, status_code=201)
        signed_in(response, token)
        return response

    @api.post("/staff/login")
    def staff_login(request: Request, body: StaffLogin):
        key = f"login:{body.username.lower()}:{client_key(request)}"
        if throttle.blocked(key):
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
        with connection(settings.database, write=True) as db:
            outcome = auth.login(db, body.username, body.password)
        if outcome is None:
            throttle.fail(key)
            raise HTTPException(401, "Username or password is not correct.")
        throttle.clear(key)
        token, row = outcome
        payload = {"username": row["username"], "role": row["role"], "demo": bool(row["demo"])}
        if body.issue_token:
            payload["token"] = token  # For scripts using Authorization: Bearer. The browser uses the cookie.
        response = JSONResponse(payload)
        signed_in(response, token)
        return response

    @api.post("/staff/logout")
    def staff_logout(request: Request):
        token = bearer(request) or request.cookies.get(auth.COOKIE, "")
        if token:
            with connection(settings.database, write=True) as db:
                auth.logout(db, token)
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(auth.COOKIE, path="/")
        return response

    @api.get("/staff/me")
    def staff_me(request: Request):
        user = staff_user(request)
        if user is None:
            raise HTTPException(401, "Staff sign-in is required.")
        return {"username": user["username"], "role": user["role"], "demo": user["demo"],
                "permissions": sorted(p for p in auth.PERMISSIONS if auth.allowed(user, p))}

    @api.get("/staff/users")
    def staff_users(request: Request):
        require(request, "users:manage")
        with connection(settings.database) as db:
            return [auth.user_view(r) for r in db.execute("SELECT * FROM staff_users ORDER BY id")]

    @api.post("/staff/users", status_code=201)
    def add_staff_user(request: Request, body: StaffUserIn):
        require(request, "users:manage")
        with connection(settings.database, write=True) as db:
            try:
                user_id = auth.create_user(db, body.username, body.password, body.role)
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "That username is already taken.") from exc
            return auth.user_view(db.execute("SELECT * FROM staff_users WHERE id=?", (user_id,)).fetchone())

    @api.patch("/staff/users/{user_id}")
    def change_staff_user(request: Request, user_id: int, body: StaffUserChange):
        actor = require(request, "users:manage")
        with connection(settings.database, write=True) as db:
            row = db.execute("SELECT * FROM staff_users WHERE id=?", (user_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Staff account could not be found.")
            if actor["id"] == user_id and (body.active is False or (body.role and body.role != "admin")):
                raise HTTPException(409, "You cannot remove your own administrator access.")
            if body.role is not None:
                db.execute("UPDATE staff_users SET role=? WHERE id=?", (body.role, user_id))
            if body.active is not None:
                db.execute("UPDATE staff_users SET active=? WHERE id=?", (int(body.active), user_id))
            if body.password is not None:
                db.execute("UPDATE staff_users SET password_hash=? WHERE id=?", (auth.hash_password(body.password), user_id))
            if body.active is False or body.password is not None or body.role is not None:
                # Any change of access ends that person's existing sessions.
                db.execute("UPDATE staff_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now(), user_id))
            return auth.user_view(db.execute("SELECT * FROM staff_users WHERE id=?", (user_id,)).fetchone())

    @app.get("/health")
    @api.get("/health")
    def health(request: Request):
        with connection(settings.database) as db:
            db.execute("SELECT 1 FROM restaurants").fetchone()
        return {"status": "ok", "speech": request.app.state.speech.capability()}

    @api.get("/capabilities")
    def capabilities(request: Request):
        with connection(settings.database) as db:
            enabled = enabled_languages(db)
        return {"speech": request.app.state.speech.capability(),
                "languages": list(registry.active(enabled, cloud_ready())),
                "language_details": registry.describe(enabled, cloud_ready()),
                "profile": settings.profile,
                "intelligence": {"provider": "sarvam" if cloud_ready() else "local", "mode": settings.intelligence
                                 if cloud_ready() else "off",
                                 **({"last_error": advisor.last_error} if advisor is not None else {})},
                "synthesis": request.app.state.synthesis.capability(),
                "confirmation": confirmation_capability(),
                "max_audio_seconds": settings.max_seconds, "max_audio_bytes": audio_limit,
                "inspector": inspector.enabled}

    def confirmation_capability():
        spoken = settings.confirmation_mode == "spoken_demo"
        return {"mode": settings.confirmation_mode, "spoken_consent_places_order": spoken,
                "hold_seconds": settings.dispatch_hold_seconds if spoken else None,
                "overlap_check": settings.overlap_check,
                "second_confirmation_seconds": settings.consent_recheck_seconds if spoken else None,
                "production_safe": not spoken}

    @api.get("/restaurants")
    def restaurants():
        with connection(settings.database) as db:
            return [dict(r) for r in db.execute("SELECT * FROM restaurants")]

    @api.get("/restaurants/{restaurant_id}/menu")
    def restaurant_menu(restaurant_id: int, archived: bool = False):
        with connection(settings.database) as db:
            rows = db.execute("SELECT id,names FROM menu_categories WHERE restaurant_id=?", (restaurant_id,)).fetchall()
            if not rows:
                raise HTTPException(404, "Restaurant could not be found.")
            items = menu(db, restaurant_id, archived=archived)
            if not archived:  # Customers never see archived dishes, even one still in another table's cart.
                items = [i for i in items if not i["archived"]]
            return {"categories": [{"id": r["id"], "names": json.loads(r["names"])} for r in rows], "items": items}

    def open_session(db, restaurant_id, table_number, language):
        if not db.execute("SELECT 1 FROM tables WHERE restaurant_id=? AND number=?",
                          (restaurant_id, table_number)).fetchone():
            raise HTTPException(404, "This demo table does not exist. Choose a table from 1 to 12.")
        sid = str(uuid4())
        db.execute("""INSERT INTO customer_sessions(id,restaurant_id,table_number,language,created_at,context)
                   VALUES (?,?,?,?,?,?)""", (sid, restaurant_id, table_number,
                                            "en-IN" if language == "auto" else language, now(),
                                            json.dumps({"language_mode": language})))
        db.execute("INSERT INTO carts(session_id) VALUES (?)", (sid,))
        return sid

    @api.post("/sessions", status_code=201)
    def create_session(body: SessionIn):
        with connection(settings.database, write=True) as db:
            sid = open_session(db, body.restaurant_id, body.table_number, body.language)
            return {"session_id": sid, "table_number": body.table_number, "language": body.language, "cart": cart(db, sid)}

    @api.patch("/sessions/{session_id}/language")
    def change_language(session_id: UUID, body: SessionLanguage):
        sid = str(session_id)
        with connection(settings.database, write=True) as db:
            session = require_session(db, sid, settings.session_hours)
            context = json.loads(session["context"])
            context["language_mode"] = body.language
            context.pop("spoken_override", None)
            locale = session["language"] if body.language == "auto" else body.language
            db.execute("UPDATE customer_sessions SET language=?,context=? WHERE id=?", (locale, json.dumps(context), sid))
        return {"language": body.language}

    def set_recheck(sid, value):
        """Open (value) or close (None) the second-confirmation window of one session. Only this key changes."""
        with connection(settings.database, write=True) as db:
            row = db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()
            context = json.loads(row["context"])
            if value is None and "consent_recheck" not in context:
                return
            if value is None:
                context.pop("consent_recheck")
            else:
                context["consent_recheck"] = value
            db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), sid))

    def recheck_open(window, challenge, version, digest):
        """The second-confirmation window this recording may use: same review, same cart version, not expired,
        and a different recording from the one that opened it (a replayed upload is not a second confirmation)."""
        return bool(window and window.get("challenge") == challenge and window.get("version") == version
                    and window.get("expires", 0) >= time.time() and window.get("digest") != digest)

    def consent_report(result, mode, step, reason):
        """What the microphone evaluation view shows about one consent recording. No audio, no receipt."""
        consent = result.get("consent") or {}
        return {"transcript": result.get("transcript"), "confirmation_mode": mode, "step": step,
                "verifier_decision": "approve" if consent.get("decision") in {"approve", "overlap"}
                else consent.get("decision"),
                "approved_by": consent.get("approved_by") or [], "overlap_score": consent.get("overlap_score"),
                "overlap_threshold": OVERLAP_THRESHOLD if step == "first" else RECHECK_OVERLAP_CEILING,
                "outside_speech_s": consent.get("outside_speech_s" if step == "first" else "outside_sustained_s"),
                "outside_limit_s": OUTSIDE_SECONDS if step == "first" else RECHECK_OUTSIDE_SECONDS,
                "overlap_reason": consent.get("overlap_reason"),
                "rejection_reason": reason, "result": "receipt" if reason is None else "refused"}

    async def hear(contents, language, session_id, allow_consent=True, diagnostics=False):
        """heard(), recorded for the Intelligence Inspector when enabled (provider, routing, consent outcome; never
        the audio). The response is unchanged."""
        if not inspector.enabled or session_id is None:
            return await heard(contents, language, session_id, allow_consent, diagnostics)
        started = time.perf_counter()
        try:
            result = await heard(contents, language, session_id, allow_consent, diagnostics)
        except SpeechProblem as exc:
            report = getattr(exc, "report", None) or getattr(exc.__cause__, "report", None) or {}
            inspection.safely(inspector.record, str(session_id), "speech", inspection.speech_record(
                {"consent_report": report} if report else None, language_mode=language,
                total_ms=round((time.perf_counter() - started) * 1000, 1),
                refused={"code": exc.code, "rejection_reason": report.get("rejection_reason")}))
            raise
        inspection.safely(lambda: inspector.record(str(session_id), "speech", inspection.speech_record(
            result, language_mode=language, total_ms=round((time.perf_counter() - started) * 1000, 1))))
        return result

    async def heard(contents, language, session_id, allow_consent=True, diagnostics=False):
        """Transcribe and, only when the consent verifier approves the recording during a review, mint a
        consent receipt. ``allow_consent=False`` (a device turn recorded while the review was still being read
        aloud) never verifies consent: that audio may contain the assistant's own voice."""
        previous = "en-IN"
        challenge = version = window = None
        if session_id is not None:
            with connection(settings.database) as db:
                session = require_session(db, str(session_id), settings.session_hours)
                previous = session["language"]
                context = json.loads(session["context"])
                language = language or context.get("language_mode", previous)
                current = cart(db, str(session_id))
                if allow_consent and current["requires_confirmation"]:
                    challenge, version = context.get("review_challenge"), current["version"]
                window = context.get("consent_recheck")
        language = language or "auto"
        report = None
        try:
            if len(contents) > audio_limit:
                raise SpeechProblem(413, "too_large", "This recording exceeds the upload limit.")
            if not contents:
                raise SpeechProblem(422, "no_speech", "The recording was empty.")
            result = await app.state.speech.transcribe(contents, language, review_pending=bool(challenge),
                                                       prior_language=previous)
            if challenge:
                report = consent_check(str(session_id), contents, challenge, version, window, result)
            elif window:
                set_recheck(str(session_id), None)  # The review is gone: so is its window.
            token = issue(consent_secret, str(session_id), challenge, result)
            if token:
                result["confirmation_receipt"] = token
            if report and (diagnostics or settings.language_diagnostics):
                result["consent_report"] = report
            return result
        except SpeechProblem as exc:
            report = report or getattr(exc, "report", None)
            locale = previous if language == "auto" else language
            problem = exc
            if locale != "en-IN":
                problem = SpeechProblem(exc.status, exc.code, message(locale, exc.code), locale)
            if report and (diagnostics or settings.language_diagnostics):
                problem.extra = {"consent_report": report}
            if problem is exc:
                raise
            raise problem from exc

    def consent_check(sid, contents, challenge, version, window, result):
        """Apply the one-voice outcome of a recording heard during a review (backend/app/overlap.py). Returns the
        diagnostics report; raises SpeechProblem when the recording is refused.

        Button mode: possible overlap is refused and the customer is pointed to the button (unchanged).
        Spoken demonstration mode: words the verifier approved but the one-voice check could not clear open a
        short window for ONE more spoken "Yes, confirm" in a fresh recording. That second recording must again be
        approved by the full consent verifier (every veto applies) and keep speech outside the consent words within
        RECHECK_OUTSIDE_SECONDS; the overlap score, which reverberant rooms push over its threshold for single
        speakers, need only stay under RECHECK_OVERLAP_CEILING (no dev single speaker in any room reached it).
        Anything else heard in the window, a cart change or the deadline closes it, and a missing detector never
        qualifies."""
        consent = result.get("consent") or {}
        decision, reason = consent.get("decision"), consent.get("overlap_reason")
        mode = settings.confirmation_mode
        digest = hashlib.sha256(contents).hexdigest()
        second = recheck_open(window, challenge, version, digest)
        step = "second" if second else "first"
        if decision == "overlap" and not settings.overlap_check:
            # No single-speaker requirement (config.overlap_check): words the verifier approved are consent from
            # anyone at the table, whoever else was talking.
            consent.update(decision="approve", approved_via="any_speaker")
            result["confirmation_confident"] = True
            decision = "approve"
        if decision == "approve":
            if window:
                set_recheck(sid, None)
            report = consent_report(result, mode, step, None)
        elif decision != "overlap":
            if window:
                set_recheck(sid, None)  # Anything else said in the window ends it: start again from the first yes.
            report = consent_report(result, mode, step, "verifier_" + str(decision or "unverified"))
        elif mode != "spoken_demo":
            refuse(consent_report(result, mode, step, reason or "overlap"), "consent_overlap")
        elif (second and reason in {"overlap_score", "speech_outside_consent"}
              and (consent.get("outside_sustained_s") or 0.0) <= RECHECK_OUTSIDE_SECONDS
              and (consent.get("overlap_score") or 0.0) < RECHECK_OVERLAP_CEILING):
            # The deliberate second confirmation: fresh audio, same review and cart version, verifier-approved (every
            # veto applied), outside speech within the room-calibrated limit. It may be granted a receipt; the stop
            # window and the dispatch-time cart-version check still follow.
            set_recheck(sid, None)
            consent.update(decision="approve", approved_via="second_confirmation")
            result["confirmation_confident"] = True
            report = consent_report(result, mode, step, None)
        elif second:
            set_recheck(sid, None)  # Still too much speech around the consent on the second try: use the button.
            refuse(consent_report(result, mode, step, reason or "overlap"), "consent_overlap")
        else:
            set_recheck(sid, {"challenge": challenge, "version": version, "digest": digest,
                              "expires": time.time() + settings.consent_recheck_seconds})
            report = consent_report(result, mode, step, reason or "overlap")
            report["recheck_seconds"] = settings.consent_recheck_seconds
            refuse(report, "consent_recheck")
        log_consent(report)
        return report

    def refuse(report, code):
        log_consent(report)
        problem = SpeechProblem(422, code, message("en-IN", code))
        problem.report = report
        raise problem

    def log_consent(report):
        # Numbers only: no transcript, audio or receipt reaches the log.
        log.info("Spoken consent: mode=%s step=%s verifier=%s overlap=%s outside=%ss reason=%s result=%s",
                 report["confirmation_mode"], report["step"], report["verifier_decision"], report["overlap_score"],
                 report["outside_speech_s"], report["rejection_reason"] or "-", report["result"])

    def begin_recording(db, sid, body):
        session = require_session(db, sid, settings.session_hours)
        if interrupt_hold(db, session, str(body.request_id), body.hold_id):
            return {"interruption_id": body.request_id, "cart": cart(db, sid)}
        if body.hold_id or cart(db, sid).get("confirmation_state") == "holding":
            raise HTTPException(409, message(session["language"], "interruption_unconfirmed"))
        return {"interruption_id": None, "cart": cart(db, sid)}

    def start_transcription(sid, interruption_id):
        with connection(settings.database, write=True) as db:
            session = require_session(db, sid, settings.session_hours)
            if interruption_id is None:
                if cart(db, sid).get("confirmation_state") != "holding":
                    return None
                # Also protect uploads from older clients as soon as they reach the server.
                interruption_id = str(uuid4())
                if not interrupt_hold(db, session, interruption_id):
                    raise HTTPException(409, message(session["language"], "interruption_unconfirmed"))
            if not advance_interruption(db, sid, interruption_id, "recording", "processing"):
                raise HTTPException(409, message(session["language"], "interruption_unconfirmed"))
            return interruption_id

    def finish_failed_interruption(sid, interruption_id):
        with connection(settings.database, write=True) as db:
            advance_interruption(db, sid, interruption_id, "processing", "cancelled")

    async def hear_recording(contents, language, session_id, interruption_id=None, *, diagnostics=False,
                             allow_consent=True):
        sid = str(session_id) if session_id else None
        if interruption_id and sid is None:
            raise HTTPException(422, "An interruption must identify its session.")
        interruption_id = await run_in_threadpool(start_transcription, sid, interruption_id) if sid else None
        usable = False
        try:
            result = await hear(contents, language, session_id, allow_consent=allow_consent and not interruption_id,
                                diagnostics=diagnostics)
            usable = not result.get("needs_review")
            if interruption_id:
                result["interruption_id"] = interruption_id
            return result
        finally:
            if interruption_id and not usable:
                await run_in_threadpool(finish_failed_interruption, sid, interruption_id)

    @api.post("/sessions/{session_id}/dispatch/recording")
    def session_recording(session_id: UUID, body: RecordingIn):
        with connection(settings.database, write=True) as db:
            return begin_recording(db, str(session_id), body)

    @api.post("/speech/transcribe")
    async def transcribe(audio: Annotated[UploadFile, File()],
                         language: Annotated[LanguageMode | None, Form()] = None,
                         session_id: Annotated[UUID | None, Form()] = None,
                         interruption_id: Annotated[UUID | None, Form()] = None,
                         diagnostics: Annotated[bool, Form()] = False):
        try:
            contents = await audio.read(audio_limit + 1)
        finally:
            await audio.close()
        result = await hear_recording(contents, language, session_id, str(interruption_id) if interruption_id else None,
                                      diagnostics=diagnostics)
        if not diagnostics and not settings.language_diagnostics:
            result.pop("diagnostics", None)
            if isinstance(result.get("consent"), dict):
                # Clients need the decision only; per-model scores and decodes are diagnostics.
                result["consent"] = {k: result["consent"].get(k) for k in ("decision", "latency_ms")}
        return result

    @api.post("/speech/synthesize")
    async def synthesize(request: Request, body: SynthesisIn):
        started = time.perf_counter()
        audio, info = await request.app.state.synthesis.speak(body.text, body.language)
        if body.session_id is not None:
            inspection.safely(lambda: inspector.record(str(body.session_id), "voice", inspection.voice_record(
                info if audio is not None else {**info, "fallback_reason": info.get("fallback_reason") or "no_audio"},
                body.language, round((time.perf_counter() - started) * 1000, 1))))
        if audio is None:
            raise SpeechProblem(503, "tts_unavailable", message(body.language, "tts_unavailable"), body.language)
        # What actually produced this recording, so the browser (and its diagnostics) can show and verify it.
        return Response(audio, media_type="audio/wav", headers={
            "Cache-Control": "no-store", **{f"X-DineFlow-TTS-{name}": str(info.get(key) or "")
                                            for name, key in (("Provider", "provider"), ("Model", "model"),
                                                              ("Voice", "voice"), ("Language", "language"),
                                                              ("Cache", "cache"), ("Fallback", "fallback_reason"))}})

    @api.get("/speech/voices")
    async def voices(request: Request):
        """Voice diagnostics: the configured voice for every offered language and the last synthesis actually used."""
        synthesis = request.app.state.synthesis
        with connection(settings.database) as db:
            offered = list(registry.active(enabled_languages(db), cloud_ready()))
        return {"languages": {code: {"configured": synthesis.identity(code)} for code in offered},
                "last_playback": synthesis.last, "cache": synthesis.capability()["cache"]}

    @api.post("/conversations/message")
    async def conversation(body: ConversationIn):
        return await respond_advised(body)

    def inspection_state(sid):
        """Committed state read outside any turn transaction (inspector only)."""
        with connection(settings.database) as db:
            session = db.execute("SELECT table_number, last_order_id, restaurant_id FROM customer_sessions WHERE id=?",
                                 (sid,)).fetchone()
            if not session:
                return None
            names = {i["id"]: i["names"].get("en-IN") or i["id"] for i in menu(db, session["restaurant_id"])}
            return {"cart": cart(db, sid), "last_order_id": session["last_order_id"],
                    "table_number": session["table_number"], "names": names}

    def staff_request_state(sid):
        with connection(settings.database) as db:
            row = db.execute("""SELECT id, table_number, reason, status, created_at, attended_at, resolved_at
                                FROM staff_requests WHERE session_id=? ORDER BY id DESC LIMIT 1""", (sid,)).fetchone()
            return dict(row) if row else None

    def record_turn(body, result, consent, channel, before, path, started):
        sid = str(body.session_id)
        after = inspection_state(sid)
        names = (after or before or {}).get("names", {})
        staff = staff_request_state(sid) if result.get("intent") == "CALL_STAFF" else None
        placed = bool(after and before and after["last_order_id"] and after["last_order_id"] != before["last_order_id"])
        language = result.get("speech_language") or result.get("language") or "en-IN"
        voice = inspection.safely(app.state.synthesis.identity, language) if hasattr(app.state, "synthesis") else None
        record = inspection.turn_record(body, result, channel=channel, consent=consent,
                                        before=(before or {}).get("cart"), after=(after or {}).get("cart"),
                                        names=names, staff=staff, path=path,
                                        total_ms=round((time.perf_counter() - started) * 1000, 1), voice=voice)
        if record.get("confirmation") is not None or placed:
            record["confirmation"] = {**(record.get("confirmation") or {}), "order_committed": placed}
        inspector.record(sid, "turn", record, table=(after or {}).get("table_number"))

    def record_event(body, result, channel, path):
        """Restaurant analytics (analytics.py): one counters-only row per completed turn, in its own short transaction
        after the turn. Never changes the turn; failures are logged and swallowed."""
        try:
            event = analytics.event_from_turn(body, result, channel, path.get("route"))
            with connection(settings.database, write=True) as db:
                row = db.execute("SELECT restaurant_id FROM customer_sessions WHERE id=?",
                                 (str(body.session_id),)).fetchone()
                if row:
                    analytics.record(db, row["restaurant_id"], str(body.session_id), event, now())
        except Exception:
            log.exception("Analytics event was not recorded")

    async def respond_advised(body, consent=None, channel="web", tentative=False):
        path = {}
        result = await inspected_turn(body, consent, channel, tentative, path)
        await run_in_threadpool(record_event, body, result, channel, path)
        result.pop("analytics", None)
        return result

    async def inspected_turn(body, consent, channel, tentative, path):
        """The turn (advised_turn), recorded for the Intelligence Inspector when it is enabled. Recording reads
        committed state before and after; it never changes the turn, and its failures are swallowed."""
        if not inspector.enabled:
            return await advised_turn(body, consent, channel, tentative, path)
        started = time.perf_counter()
        sid = str(body.session_id)
        before = await run_in_threadpool(inspection.safely, inspection_state, sid)
        try:
            try:
                result = await advised_turn(body.model_copy(update={"diagnostics": True}), consent, channel,
                                            tentative, path)
            except (HTTPException, SpeechProblem):
                raise
            except Exception:
                if body.diagnostics:
                    raise
                # Diagnostics were only switched on for the inspector: never let them break a customer's turn. The
                # failed attempt rolled back completely (database.connection), so run the turn exactly as without
                # the inspector.
                log.exception("Turn failed with inspector diagnostics; retrying without them")
                path.clear()
                path["diagnostics_failed"] = True
                result = await advised_turn(body, consent, channel, tentative, path)
        except Exception as exc:
            if isinstance(exc, (HTTPException, SpeechProblem)):
                record = inspection.safely(inspection.refusal_record, body, exc, channel=channel,
                                           total_ms=round((time.perf_counter() - started) * 1000, 1),
                                           before=(before or {}).get("cart"), names=(before or {}).get("names", {}))
                if record:
                    inspection.safely(inspector.record, sid, "refused", record, (before or {}).get("table_number"))
            raise
        await run_in_threadpool(inspection.safely, record_turn, body, result, consent, channel, before, path, started)
        if not body.diagnostics:
            result.pop("diagnostics", None)  # The customer's response is unchanged by inspection.
        return result

    async def advised_turn(body, consent=None, channel="web", tentative=False, path=None):
        """A turn with optional hosted advice. Local understanding runs first as a dry run (rolled back); only if it
        is uncertain, or the customer speaks a cloud-assisted language, is Sarvam Conversations consulted -- outside
        any database transaction. The real turn then runs once, with the validated advice available."""
        insight = None
        path = {} if path is None else path  # Inspector: what actually ran, filled in as it happens.
        path.update(cloud_ready=cloud_ready(), advisor_mode=getattr(advisor, "mode", None), consulted=False)
        if cloud_ready() and consent is None:
            try:
                await run_in_threadpool(respond, body.model_copy(update={"diagnostics": True}), None, channel, None, True)
            except Preview as preview:
                path["advisory_reasons"] = list(preview.result.get("why") or [])
                if path["advisory_reasons"]:
                    asked = time.perf_counter()
                    insight = await consult(body, preview.result)
                    # Read at once: Advisor.consult sets last_error just before it returns (no await in between).
                    path.update(consulted=True, sarvam_ms=round((time.perf_counter() - asked) * 1000, 1),
                                insight_received=insight is not None,
                                fallback_reason=getattr(advisor, "last_error", None) if insight is None else None)
            except Exception:  # The dry run must never break the real turn (it will raise the same error itself).
                insight = None
        result = await run_in_threadpool(respond, body, consent, channel, insight, False, tentative)
        transactional = result.pop("transactional", False)
        if (not result.get("localize_to") and cloud_ready() and advisor.mode == "enhanced" and settings.natural_replies
                and phrasable({**result, "transactional": transactional})):
            result["localize_to"] = result.get("language") or "en-IN"  # Natural, grounded wording (enhanced).
        if result.get("localize_to"):
            asked = time.perf_counter()
            await localize(result, str(body.session_id))
            path.update(localization_ms=round((time.perf_counter() - asked) * 1000, 1),
                        localized=result.get("localized"),
                        localization=dict(advisor.last_localization or {}) if advisor is not None else None)
        path["route"] = ("sarvam_assisted" if path.get("insight_received") or path.get("localized")
                         else "local_after_cloud_unavailable" if path.get("consulted") else "local")
        return result

    def phrasable(result):
        """Replies the enhanced profile may reword. Reviews, confirmations, orders, holds, staff calls, errors and every
        transactional acknowledgement or question (a cart change, an offer to change it, a clarification) keep their
        exact verified wording: a reworded "added 1 × Masala Dosa ... 2 × Chicken Biryani" said "added two masala
        dosas" live (2026-12-12), and the number check accepted it because "two" was in the reply."""
        return (result.get("assistant_message") and not result.get("order") and not result.get("dispatch")
                and not result.get("transactional")
                and not result.get("dietary_safety")
                and not result.get("group_plan")
                and not result.get("requires_confirmation") and not (result.get("cart") or {}).get("requires_confirmation")
                and result.get("intent") not in {"CALL_STAFF", "CLEAR_CART", "CONFIRM_ORDER", "CANCEL_ORDER", "CANCEL_CONFIRMATION",
                                                 "REQUEST_CONFIRMATION", "CHECK_ORDER_STATUS"})

    async def consult(body, local):
        why = local.get("why")
        if not why:
            return None
        return await advisor.consult(str(body.session_id), body.text, local["language"], local["items"],
                                     local["lines"], local["version"], local["context"], local["memory"],
                                     local["local"], why)

    async def localize(result, sid):
        target = result.pop("localize_to")
        english = result["assistant_message"]
        with connection(settings.database) as db:
            items = {i["id"]: i for i in menu(db)}
            row = db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()
        recent = [turn.get("waiter", "") for turn in (json.loads(row[0]).get("dialogue", []) if row else [])][-3:-1]
        names = sorted(lexicon.dishes_in(english, items))
        # Allergy acknowledgements and estimate disclosures have hand-written sentences in each cloud-assisted
        # language: a reply made only of them is never reworded by a model (diet_localize.template), and costs nothing.
        from .diet_localize import template as dietary_template
        text = dietary_template(english, target, items) if cloud_ready() else None
        if text is not None and advisor is not None:
            advisor.last_localization = {"language": target, "attempts": 0, "rejected": [], "cache": None,
                                         "template": True}
        if text is None:
            text = await advisor.localize(english, target, items, names, recent) if cloud_ready() else None
        if text:
            result["assistant_message"], result["speech_text"] = text, speech_text(text, target)
            result["english_message"] = english
            result["localized"] = True
        else:
            result["localized"] = False  # Shown in English rather than an unverified translation.
        # The language the words are actually in, which the voice must speak: an English fallback is read by the
        # English voice, never by a regional voice reading English words with a regional language code.
        # (On that fallback the turn's own speech_text is kept: it was composed in English with this turn's spoken
        # quantity forms, spoken.speech_for.)
        result["speech_language"] = target if text or registry.REGISTRY[target].native_tier else "en-IN"
        if result.get("diagnostics") is not None and advisor is not None:
            result["diagnostics"]["localization"] = advisor.last_localization

    async def in_customer_language(text, language):
        """A templated message outside a conversation turn (dispatch, order status, errors) in the customer's
        language: the native languages have hand-written text already; cloud-assisted ones go through the same
        verified localization as conversation replies. Returns (text, language the text is in)."""
        if not text or language not in registry.REGISTRY or registry.REGISTRY[language].native_tier:
            return text, language
        if advisor is None or not cloud_ready():
            return text, "en-IN"
        with connection(settings.database) as db:
            items = {i["id"]: i for i in menu(db)}
        localized = await advisor.localize(text, language, items, sorted(lexicon.dishes_in(text, items)))
        return (localized, language) if localized else (text, "en-IN")

    # Frontend i18n "confirm", "cancelCommand" and "reviewCommand": each language's button label -> the English
    # command the transaction engine reads (multilingual.SCREEN_LABELS).
    SCREEN_COMMANDS = {normalize(label): command for command in lexicon.BUTTON_COMMANDS
                       for label in (command, *lexicon.SCREEN_LABELS[command].values())}
    SCREEN_LANGUAGES = {normalize(label): code for command in lexicon.BUTTON_COMMANDS
                        for code, label in lexicon.SCREEN_LABELS[command].items()}

    def preview_facts(db, session, body, language, context, native):
        """What the advisor needs, read from the dry run: nothing is sent unless ``why`` is non-empty."""
        from .memory import load as load_memory
        items = {i["id"]: i for i in menu(db, session["restaurant_id"])}
        local = clocks.local_time(db, clocks.resolve(clock, db, session["restaurant_id"]), session["restaurant_id"])
        clocks.apply_schedule(items, local)
        current = cart(db, session["id"])
        return {"language": language, "items": items, "lines": current["items"], "version": current.get("version"),
                "context": context, "memory": load_memory(context, language if native else "en-IN"), "local": local}

    def respond(body: ConversationIn, consent=None, channel="web", insight=None, preview=False, tentative=False):
        sid = str(body.session_id)
        hold_seconds = 0
        with connection(settings.database, write=True) as db:
            dispatch_due(db, sid)  # A turn after the stop window first sees the order that was placed.
            session = require_session(db, sid, settings.session_hours)
            interrupted = False
            if body.interruption_id:
                recording_id = str(body.interruption_id)
                if body.source == "browser":
                    advance_interruption(db, sid, recording_id, "recording", "processing")
                interrupted = advance_interruption(db, sid, recording_id, "processing", "cancelled")
                if not interrupted:
                    raise HTTPException(409, message(session["language"], "interruption_unconfirmed"))
            elif cart(db, sid).get("confirmation_state") in {"recording", "processing"}:
                # A fresh action after abandonment or refresh supersedes the incomplete recording.
                interrupted = stop_hold(db, sid)
            context = json.loads(session["context"])
            mode = body.language or context.get("language_mode", session["language"])
            reason, mixed = "override", False
            usable = registry.active(enabled_languages(db), cloud_ready())
            written = registry.script_of(body.text)
            heard = body.spoken_language if body.spoken_language in usable else None
            # The on-screen review buttons send these exact commands: a deliberate action in the conversation's
            # language, never a language switch, and never a hosted interpretation (which may not place an order).
            screen_command = body.source == "text" and normalize(body.text) in SCREEN_COMMANDS
            asked = explicit_switch(body.text) if mode == "auto" and not screen_command else None
            if asked in usable:
                language, reason = asked, "explicit_request"  # "Speak in Tamil": respected in every language.
                context["spoken_override"] = language
            elif mode == "auto" and screen_command:
                # A button's words belong to the language the screen showed; English labels keep the conversation's.
                labelled = SCREEN_LANGUAGES.get(normalize(body.text))
                language = labelled if labelled in usable else session["language"]
                reason = "screen_command"
            elif mode == "auto" and written in usable and not registry.REGISTRY[written].native_tier:
                language, reason = written, "native_script"
            elif (mode == "auto" and heard and not registry.REGISTRY[heard].native_tier
                  and (not written or registry.REGISTRY[heard].scripts == registry.REGISTRY[written].scripts)
                  and len(body.text.split()) >= 2):
                # Speech identified a cloud language: trust it when the transcript has no script of its own or shares
                # that language's script (Marathi transcribed in Devanagari was answered in Hindi, Round 5).
                language, reason = heard, "acoustic_decode"
            elif (mode == "auto" and written == "hi-IN" and "mr-IN" in usable and not heard
                  and lexicon.devanagari_language(body.text) == "mr-IN"):
                language, reason = "mr-IN", "native_script"  # Typed Marathi: its own words, not Hindi's.
            elif mode == "auto":
                language, reason, mixed = resolve_locale(body.text, session["language"], body.spoken_language)
                if (reason == "session_context" and written in usable and written != language
                        and language in registry.REGISTRY and not registry.REGISTRY[language].native_tier):
                    # Text in another enabled language's script ("दो मसाला डोसा" after Tamil): switch, keep the cart.
                    language, reason = written, "native_script"
                if reason == "explicit_request":
                    context["spoken_override"] = language
                elif reason in {"native_script", "lexical"}:
                    context.pop("spoken_override", None)
                elif context.get("spoken_override"):
                    language, reason = context["spoken_override"], "spoken_preference"
            else:
                language = mode
            # Active conversation language (docs/REAL_WORLD_VOICE.md): a short turn made only of dish names, numbers
            # and yes/no ("મસાલા દોસા." after an English "which dosa?") is no evidence of a language, so it keeps the
            # conversation's language, and its words are read as that turn's English canonical reading when they
            # are in another script (or when the language is cloud-assisted, which needs no model for them).
            active = context.get("active_language")
            neutral = None
            if (mode == "auto" and not screen_command and consent is None and active in usable
                    and reason != "explicit_request"):
                neutral = lexicon.neutral_reading(body.text, {i["id"]: i for i in menu(db, session["restaurant_id"])},
                                                  active)
                if (neutral and heard == "en-IN" and body.text.isascii()
                        and set(normalize(body.text).split()) & ENGLISH_CUES):
                    # English speech AND an English function word ("one filter coffee please" after Malayalam):
                    # reliable evidence that the customer switched back (locale.resolve_locale, Round 5).
                    neutral = None
                if neutral:
                    language, reason = active, "active_language"
            model_language = getattr(insight, "language", None)
            if (not neutral and mode == "auto" and written and model_language in usable and model_language != language
                    and not registry.REGISTRY[model_language].native_tier
                    and registry.REGISTRY[model_language].scripts == registry.REGISTRY[written].scripts):
                # Same script, different language (Marathi in Devanagari): the model's identification decides.
                language, reason = model_language, "model_language"
            current = session["language"]
            if (mode == "auto" and written and reason not in {"explicit_request", "model_language", "active_language"}
                    and current in usable and current != language and not registry.REGISTRY[current].native_tier
                    and registry.REGISTRY[current].scripts == registry.REGISTRY[written].scripts
                    and len(body.text.split()) <= 4):
                # A short turn in the same script ("आणि दोन इडली") keeps the conversation's language.
                language, reason = current, "session_context"
            if not neutral:
                context["active_language"] = language  # A turn with words of its own sets the conversation's language.
            intent_text = body.text
            if consent == "gesture":
                intent_text = "yes confirm"  # The caller verified a deliberate device gesture for this review.
            elif body.source != "text":
                challenge = context.get("review_challenge")
                if body.source == "local" and verifies(consent_secret, sid, challenge, body.text, body.confirmation_receipt):
                    # The server's own consent verifier approved this recording for this review; the transcript may
                    # be an imperfect spelling ("yes please my order"), so the intent comes from the receipt.
                    intent_text = "yes confirm"
                    if settings.spoken_dispatch == "button" and cart(db, sid)["requires_confirmation"]:
                        key = "consent_needs_button" + ("_device" if channel == "device" else "")
                        raise SpeechProblem(422, "consent_needs_button", message(language, key), language)
                    hold_seconds = settings.dispatch_hold_seconds
                elif challenge and cart(db, sid)["requires_confirmation"] and (
                        normalize(body.text) in VOCABULARY["confirm"]
                        or consent_class(body.text) in {"approve", "affirm_uncertain"}):
                    # Consent-like speech without verified consent: say plainly that nothing was sent.
                    raise SpeechProblem(422, "uncertain_confirmation", message(language, "uncertain_confirmation"),
                                        language)
            if body.request_id:
                receipts = context.setdefault("recent_requests", [])
                request_id = str(body.request_id)
                if request_id in receipts:
                    raise HTTPException(409, "This request was already applied. Refresh your cart.")
                context["recent_requests"] = [*receipts[-31:], request_id]
            if (mode == "auto" and written and written not in usable and written in registry.REGISTRY
                    and not registry.REGISTRY[written].native_tier and not screen_command and consent is None
                    and not neutral):
                # Written in a cloud-assisted language that is not available now (no key, budget reached, provider
                # paused after a rate limit): "unsupported offline" (docs/MULTILINGUAL.md). Say so, as when the model
                # call itself fails below; never read it with another language's parser, which acted on some of these
                # turns ("இட்லி") and not others ("இரண்டு இட்லி") only by accident of which words it knew.
                result = {"assistant_message": message("en-IN", "cloud_language_unavailable",
                                                       name=registry.REGISTRY[written].name),
                          "intent": "UNKNOWN_INTENT", "requires_clarification": True, "language": "en-IN",
                          "cart": cart(db, sid), "conversation_state": session["state"]}
                if interrupted:
                    result["assistant_message"] = message("en-IN", "interruption_review") + " " + result["assistant_message"]
                result["speech_text"] = speech_text(result["assistant_message"], "en-IN")
                result["transcript"] = body.text
                return result
            if language not in usable:
                language = "en-IN" if language not in registry.NATIVE else language
            native = registry.REGISTRY[language].native_tier
            if preview:
                facts = preview_facts(db, session, body, language, context, native)
                if native:
                    local = converse(db, session, intent_text, language, intent_provider, context=json.loads(
                        session["context"]), locale_reason=reason, diagnostics=True, fallback=None,
                        now=clocks.resolve(clock, db, session["restaurant_id"]), interrupted=interrupted)
                    found = (local.get("diagnostics") or {}).get("meaning") or {}
                    semantic = found if found.get("layer") == "semantic" and "confidence" in found else None
                    # Dietary turns (docs/DIETARY_INTELLIGENCE.md) are decided by deterministic rules from the
                    # restaurant's records: never sent to the model, never reworded, no paid call.
                    facts["why"] = [] if local.get("dietary_safety") or local.get("group_plan") else advisory_reasons(
                        advisor.mode, language=language, native=True, intent=local.get("intent"), semantic=semantic,
                        semantic_only=bool(found.get("semantic_only_edit")),
                        unfamiliar=local.get("assistant_message") in {message(language, "unknown"),
                                                                       message(language, "unknown_item"),
                                                                       message(language, "offer_staff_after_failures")},
                        misunderstood=bool(context.get("misunderstood", 0) >= 1),
                        recommend_words=len(body.text.split()), mixed=mixed,
                        review_pending=bool(local.get("cart", {}).get("requires_confirmation"))
                        and local.get("intent") in {"CONFIRM_ORDER", "CANCEL_CONFIRMATION"})
                else:
                    # A language-neutral turn is read from its own words (canonical reading): no model call.
                    facts["why"] = [] if screen_command or neutral or reason == "explicit_request" else ["cloud_language"]
                raise Preview(facts)
            rendered = False
            canonical = bool(neutral and intent_text == body.text and (neutral["foreign"] or not native))
            if canonical:
                intent_text = neutral["canonical"]  # "મસાલા દોસા." in an English conversation -> "Masala Dosa".
            turn_text, turn_language = intent_text, language
            if not native and (canonical or reason == "explicit_request"):
                turn_language, rendered = "en-IN", True  # Composed in English, localized after the transaction.
            elif not native and (consent is not None or screen_command):
                # A verified gesture, spoken consent or an on-screen button: no interpretation involved. The reply
                # is still localized after the transaction.
                turn_language = "en-IN"
                if screen_command and consent is None:
                    turn_text = SCREEN_COMMANDS[normalize(body.text)]  # "അതെ, സ്ഥിരീകരിക്കുക" -> "Yes, confirm"
            elif not native:
                # Cloud-assisted language: the transaction engine reads a verified English rendering; replies are
                # composed in English and localized after the transaction (respond_advised).
                from .intelligence import verify_gloss
                turn_language, rendered = "en-IN", True
                items_now = {i["id"]: i for i in menu(db, session["restaurant_id"])}
                if insight is None:
                    result = {"assistant_message": message("en-IN", "cloud_language_unavailable",
                                                           name=registry.REGISTRY[language].name),
                              "intent": "UNKNOWN_INTENT", "requires_clarification": True, "language": language,
                              "cart": cart(db, sid), "conversation_state": session["state"]}
                    if interrupted:
                        result["assistant_message"] = message("en-IN", "interruption_review") + " " + result["assistant_message"]
                    result["speech_text"] = speech_text(result["assistant_message"], "en-IN")
                    result["transcript"] = body.text
                    return result
                from dataclasses import replace as with_fields
                from .intelligence import english_only
                if insight.english:
                    insight = with_fields(insight, english=english_only(insight.english))
                answer = lexicon.bare_answer(body.text, language) if consent is None else None
                if answer:
                    turn_text = answer  # A bare "हो" / "ହଁ" / "ഇല്ല": the customer's own word decides, not the rendering.
                elif (gloss := verify_gloss(body.text, insight.english, items_now, language))[0] and consent is None:
                    turn_text = insight.english
                elif (consent is None and "correction" in gloss[1]
                      and status_quo(body.text, items_now, cart(db, sid)["items"]) is None):
                    # (A plain "leave it as it is" in the customer's own words goes on, tentatively, to
                    # conversation.converse, which answers it from those words: nothing changes either way.)
                    # The customer corrected themselves and the rendering dropped it ("two biryani, no, one is
                    # enough" -> "two chicken biryani"). Reading the rendering back would offer the uncorrected order;
                    # nothing changes and the customer is asked for the final order once more.
                    result = {"assistant_message": message("en-IN", "correction_unclear"), "intent": "UNKNOWN_INTENT",
                              "requires_clarification": True, "language": language, "cart": cart(db, sid),
                              "conversation_state": session["state"], "localize_to": language,
                              "understood_as": insight.english, "transcript": body.text}
                    result["speech_text"] = speech_text(result["assistant_message"], "en-IN")
                    db.execute("UPDATE customer_sessions SET language=? WHERE id=?", (language, sid))
                    if body.diagnostics:
                        result["diagnostics"] = {"gloss_problems": gloss[1]}
                    return result
                else:
                    # The rendering lost or changed something: this turn may answer or ask, never change the cart.
                    tentative = True
            if body.source == "local" and consent is None and not tentative:
                # A spoken request that looks misheard ("to plate veg biryani"): read the change back first.
                from .understanding import doubtful_request
                tentative = doubtful_request(body.text, {i["id"]: i for i in menu(db, session["restaurant_id"])}) \
                    is not None
            if tentative:
                from copy import deepcopy
                from .conversation import cart_counts
                before, saved_context = cart_counts(db, sid), deepcopy(context)
                db.execute("SAVEPOINT tentative_turn")
            version_before = cart(db, sid).get("version")
            result = converse(db, session, turn_text, turn_language, intent_provider, context=context,
                              locale_reason=reason, diagnostics=body.diagnostics, fallback=fallback_provider,
                              hold_seconds=hold_seconds, now=clocks.resolve(clock, db, session["restaurant_id"]),
                              insight=insight, rendered=rendered,
                              model_first=insight is not None and advisor is not None and advisor.mode == "enhanced",
                              phrased=language == "en-IN" or rendered or settings.natural_replies,
                              # The customer's own words: a cancel they say ("నా ఆర్డర్ రద్దు చేయండి") is decided on
                              # these alone (cancel_order_words), so it holds even when the rendering made the turn
                              # tentative; nothing else uses them to change anything.
                              original=body.text if rendered else None, interrupted=interrupted)
            if tentative and cart_counts(db, sid) != before:
                # Two recognisers disagreed about this recording: the change is read back as a question instead.
                after = cart_counts(db, sid)
                db.execute("ROLLBACK TO SAVEPOINT tentative_turn")
                db.execute("RELEASE SAVEPOINT tentative_turn")
                ops = [{"op": "add", "item": k, "qty": q - before.get((k, i), 0), "instruction": i}
                       for (k, i), q in after.items() if q > before.get((k, i), 0)]
                ops += [{"op": "remove", "item": k, "qty": None, "instruction": None}
                        for (k, i) in before if (k, i) not in after]
                ops += [{"op": "set", "item": k, "qty": q, "instruction": None}
                        for (k, i), q in after.items() if 0 < q < before.get((k, i), 0)]
                from .conversation import offer_text
                from .transaction_meaning import guard_offer, held, reversed_offer
                items_now = {i["id"]: i for i in menu(db, session["restaurant_id"])}
                lines_now = cart(db, sid)["items"]
                # The read-back keeps the direction of what the customer said: a reduction or removal is never offered
                # back as an addition ("ഒരു ... കുറയ്ക്കൂ" read as "one more" asked "shall I add one more?").
                words = (turn_text, body.text if rendered else None)
                proposed = ops
                ops, absent = guard_offer(proposed, lines_now, items_now, *words)
                ops = ops or reversed_offer(proposed, lines_now, items_now, *words)
                kept = [] if ops else held(proposed, lines_now, items_now, *words)
                if ops:
                    saved_context["offer"] = {"ops": ops, "kind": "edit", "at": time.time(),
                                              "version": cart(db, sid)["version"]}
                db.execute("UPDATE customer_sessions SET context=? WHERE id=?",
                           (json.dumps(saved_context, ensure_ascii=False), sid))
                shown = (offer_text(ops, items_now, turn_language, lines_now) if ops
                         else message(turn_language, "kept_named", item=items_now[kept[0]]["names"][turn_language])
                         if kept
                         else message(turn_language, "missing_named", item=items_now[absent[0]]["names"][turn_language])
                         if absent else message(turn_language, "heard_check", transcript=turn_text))
                result.update({"assistant_message": shown, "speech_text": speech_text(shown, turn_language),
                               "intent": "UNKNOWN_INTENT", "requires_clarification": True, "cart": cart(db, sid),
                               "tentative": True})
            elif tentative:
                db.execute("RELEASE SAVEPOINT tentative_turn")
            # A turn that changed the order, or asks about changing it, is answered with the verified template only
            # (phrasable): its quantities and dishes come from the committed cart and are never reworded.
            result["transactional"] = (cart(db, sid).get("version") != version_before
                                       or result.get("intent") in TRANSACTIONAL_INTENTS
                                       or bool(json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?",
                                                                     (sid,)).fetchone()[0]).get("offer"))
                                       or bool(result.get("requires_clarification"))
                                       or (result.get("diagnostics") or {}).get("stage") == "dialogue_planner"
                                       or any(name.lower() in (result.get("assistant_message") or "").lower()
                                              for line in cart(db, sid)["items"]
                                              for name in line["names"].values() if name))
            if not native:
                db.execute("UPDATE customer_sessions SET language=? WHERE id=?", (language, sid))
                result["language"], result["localize_to"] = language, language
                result["understood_as"] = turn_text if turn_text != body.text else None
            elif canonical and turn_text != body.text:
                result["understood_as"] = turn_text  # Inspector: the canonical reading of a neutral turn.
            result["transcript"] = body.text
            if result.get("requires_confirmation") and settings.spoken_dispatch == "button":
                # A fresh review: ask for the deliberate confirmation rather than a spoken "yes".
                said = message(result["language"], "review_spoken_instruction")
                ask = message(result["language"], "review_device_button" if channel == "device" else "review_instruction_button")
                result["assistant_message"] = result["assistant_message"].replace(said, ask)
                result["speech_text"] = speech_text(result["assistant_message"], result["language"])
            if result.get("dispatch") and result.get("conversation_state") == "DISPATCH_PENDING":
                hint = message(result["language"], "dispatch_stop_hint" + ("_device" if channel == "device" else ""))
                result["assistant_message"] = f'{result["assistant_message"]} {hint}'
                result["speech_text"] = f'{result["speech_text"]} {hint}'
                # The stop window starts when the announcement has been heard, not while it is still being spoken:
                # ~14 characters a second here; a device turn replaces this with the real audio length.
                talk = round(len(result["speech_text"]) / 14, 1)
                db.execute("UPDATE carts SET dispatch_at=? WHERE session_id=?", (time.time() + hold_seconds + talk, sid))
                result["dispatch"] = {"seconds": round(hold_seconds + talk, 1), "announcement_seconds": talk,
                                      "hold_id": cart(db, sid).get("hold_id")}
            if body.diagnostics:
                result.setdefault("diagnostics", {})["locale"] = {"mode": mode, "reason": reason, "mixed": mixed,
                                                   "acoustic_decode": body.spoken_language}
            return result

    def dispatch_result(db, session, key, order=None):
        language = session["language"]
        current = cart(db, session["id"])
        values = {"number": order["number"], "status": message(language, order["status"])} if order else {}
        if key == "dispatch_pending":
            values = {"seconds": max(1, round(current.get("dispatch_in", 0)))}
        text = message(language, key, **values) if key else None
        return {"state": {"dispatch_pending": "pending", "placed": "placed", "dispatch_stopped": "stopped",
                          "order_cancelled": "cancelled"}.get(key, key or "none"),
                "assistant_message": text, "order": order, "cart": current, "language": language,
                "dispatch": {"seconds": current["dispatch_in"], "hold_id": current.get("hold_id")}
                if "dispatch_in" in current else None}

    def dispatch_status(db, sid):
        """Where a held order stands: still pending, placed (dispatch_due ran), or nothing to report."""
        dispatch_due(db, sid)
        session = require_session(db, sid, settings.session_hours)
        current = cart(db, sid)
        if "dispatch_in" in current:
            return dispatch_result(db, session, "dispatch_pending")
        if current.get("confirmation_state") in {"recording", "processing", "cancelled"}:
            return dispatch_result(db, session, None)
        done = json.loads(session["context"]).get("dispatched") or {}
        if done.get("order_id") and done.get("order_id") == session["last_order_id"]:
            return dispatch_result(db, session, done["key"], order_view(db, done["order_id"]))
        return dispatch_result(db, session, None)

    def stop_dispatch(db, sid):
        """The Stop button / double press. Before the deadline the hold is withdrawn and nothing reaches the
        kitchen. Just after it, the order that was placed is cancelled if the kitchen has not accepted it (the
        same rule as "cancel my order"); otherwise the customer is told truthfully that staff must help."""
        dispatch_due(db, sid)
        session = require_session(db, sid, settings.session_hours)
        if stop_hold(db, sid):
            context = json.loads(session["context"])
            for name in ("review_challenge", "review_issued_at", "review_playback_until"):
                context.pop(name, None)
            state = "CART_ACTIVE" if cart(db, sid)["items"] else "BROWSING"
            db.execute("UPDATE customer_sessions SET context=?, state=? WHERE id=?", (json.dumps(context), state, sid))
            return dispatch_result(db, session, "dispatch_stopped")
        done = json.loads(session["context"]).get("dispatched") or {}
        if done.get("order_id") and done["order_id"] == session["last_order_id"]:
            key, order = customer_cancel(db, sid, done["order_id"])
            return dispatch_result(db, session, key, order)
        return dispatch_result(db, session, "gesture_no_review")

    def with_connection(action, sid):
        with connection(settings.database, write=True) as db:
            return action(db, sid)

    async def localized_dispatch(result):
        """Order placed / stopped / cancelled, in the customer's language (in_customer_language). The committed
        order in ``result`` is never touched: only the sentence announcing it is translated and checked."""
        result["assistant_message"], result["speech_language"] = await in_customer_language(
            result.get("assistant_message"), result.get("language"))
        result["speech_text"] = speech_text(result["assistant_message"], result["speech_language"]) \
            if result.get("assistant_message") else None
        return result

    @api.post("/sessions/{session_id}/dispatch")
    async def session_dispatch(session_id: UUID):
        return await localized_dispatch(await run_in_threadpool(with_connection, dispatch_status, str(session_id)))

    @api.post("/sessions/{session_id}/dispatch/stop")
    async def session_dispatch_stop(session_id: UUID):
        return await localized_dispatch(await run_in_threadpool(with_connection, stop_dispatch, str(session_id)))

    @api.get("/sessions/{session_id}/cart")
    def get_cart(session_id: UUID):
        sid = str(session_id)
        with connection(settings.database) as db:
            session = require_session(db, sid, settings.session_hours)
            return {**cart(db, sid), "state": session["state"], "table_number": session["table_number"], "language": session["language"],
                    "order": order_view(db, session["last_order_id"]) if session["last_order_id"] else None}

    @api.post("/sessions/{session_id}/cart/items", status_code=201)
    def add_to_cart(session_id: UUID, body: CartAdd):
        sid = str(session_id)
        with connection(settings.database, write=True) as db:
            session = require_session(db, sid, settings.session_hours)
            item = next((i for i in menu(db, session["restaurant_id"]) if i["id"] == body.item_id), None)
            if not item:
                raise HTTPException(404, "Menu item could not be found.")
            # A configured serving schedule applies to button orders too (restaurant-local time).
            clocks.apply_schedule({item["id"]: item}, clocks.local_time(db, clocks.resolve(clock, db, session["restaurant_id"]),
                                                                       session["restaurant_id"]))
            try:
                add(db, sid, item, body.quantity, body.instruction)
            except OrderProblem as exc:
                raise HTTPException(409, {"unavailable": "This item is unavailable.",
                                         "quantity": "Maximum quantity is 20 per preparation.",
                                         "unsupported_instruction": "That change is unavailable for this dish."}[str(exc)]) from exc
            return changed_cart(db, sid, item["id"])

    def changed_cart(db, sid, item_id):
        session = require_session(db, sid, settings.session_hours)
        context = json.loads(session["context"])
        context.pop("clarify", None)
        context["last_item"] = item_id
        db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), sid))
        invalidate(db, sid)
        return cart(db, sid)

    def modify_line(session_id, line_id, quantity):
        sid = str(session_id)
        with connection(settings.database, write=True) as db:
            require_session(db, sid, settings.session_hours)
            line = next((i for i in cart(db, sid)["items"] if i["id"] == str(line_id)), None)
            if not line:
                raise HTTPException(404, "Cart line could not be found.")
            if quantity > line["quantity"] and not line["available"]:
                raise HTTPException(409, "This item is unavailable.")
            set_line(db, sid, line["item_id"], quantity, line["unit_price_paise"], line["instruction"])
            return changed_cart(db, sid, line["item_id"])

    @api.patch("/sessions/{session_id}/cart/items/{line_id}")
    def change_cart_line(session_id: UUID, line_id: UUID, body: CartChange):
        return modify_line(session_id, line_id, body.quantity)

    @api.delete("/sessions/{session_id}/cart/items/{line_id}")
    def delete_cart_line(session_id: UUID, line_id: UUID):
        return modify_line(session_id, line_id, 0)

    @api.get("/orders")
    def orders(request: Request):
        require(request, "orders:read")
        with connection(settings.database) as db:
            ids = db.execute("""SELECT id FROM orders
                WHERE status NOT IN ('COMPLETED','CANCELLED')
                UNION ALL SELECT id FROM (SELECT id FROM orders WHERE status IN ('COMPLETED','CANCELLED')
                ORDER BY created_at DESC LIMIT 50)""").fetchall()
            return sorted((order_view(db, row["id"]) for row in ids), key=lambda o: o["created_at"], reverse=True)

    @api.get("/orders/{order_id}")
    def order(request: Request, order_id: UUID):
        require(request, "orders:read")
        with connection(settings.database) as db:
            result = order_view(db, str(order_id))
            if not result:
                raise HTTPException(404, "Order could not be found.")
            return result

    @api.get("/sessions/{session_id}/orders/{order_id}")
    def customer_order(session_id: UUID, order_id: UUID):
        """A customer sees an order only through the (unexpired) session that placed it. A guessed or other
        table's order id is indistinguishable from a missing one."""
        with connection(settings.database) as db:
            require_session(db, str(session_id), settings.session_hours)
            owner = db.execute("SELECT session_id FROM orders WHERE id=?", (str(order_id),)).fetchone()
            if owner is None or owner["session_id"] != str(session_id):
                raise HTTPException(404, "Order could not be found.")
            return order_view(db, str(order_id))

    @api.patch("/orders/{order_id}/status")
    def change_status(request: Request, order_id: UUID, body: StatusChange):
        require(request, "orders:status")
        with connection(settings.database, write=True) as db:
            try:
                result = update_status(db, str(order_id), body.status)
            except OrderProblem as exc:
                raise HTTPException(409, str(exc)) from exc
            if not result:
                raise HTTPException(404, "Order could not be found.")
            return result

    @api.post("/orders/{order_id}/allergy-checks/{check_id}")
    def decide_allergy_check(request: Request, order_id: UUID, check_id: int, body: AllergyDecision):
        """Kitchen allergy verification (docs/DIETARY_INTELLIGENCE.md): only kitchen staff and administrators may record
        it. Opening or accepting a ticket never verifies anything; this explicit decision does."""
        user = require(request, "orders:status")
        with connection(settings.database, write=True) as db:
            row = db.execute("SELECT order_id FROM allergy_checks WHERE id=?", (check_id,)).fetchone()
            if not row or row["order_id"] != str(order_id):
                raise HTTPException(404, "Allergy verification could not be found.")
            try:
                return verify_allergy(db, check_id, body.outcome, user["username"], body.note)
            except OrderProblem as exc:
                raise HTTPException(409, str(exc)) from exc

    @api.get("/inspector/sessions")
    def inspector_sessions(request: Request):
        """Intelligence Inspector (administrators): recently active sessions on this server since it started."""
        require(request, "inspector:read")
        if not inspector.enabled:
            raise HTTPException(404, "The Intelligence Inspector is not enabled on this deployment.")
        return {"sessions": inspector.sessions()}

    @api.get("/inspector/sessions/{session_id}")
    def inspector_session(request: Request, session_id: UUID):
        """One session's recorded events plus its live committed state (cart, last order, staff request)."""
        require(request, "inspector:read")
        if not inspector.enabled:
            raise HTTPException(404, "The Intelligence Inspector is not enabled on this deployment.")
        sid = str(session_id)
        events = inspector.events(sid)
        if events is None:
            raise HTTPException(404, "No inspected turns for this session.")
        with connection(settings.database) as db:
            session = db.execute("SELECT table_number, language, state, last_order_id, restaurant_id "
                                 "FROM customer_sessions WHERE id=?", (sid,)).fetchone()
            live = None
            if session:
                names = {i["id"]: i["names"].get("en-IN") or i["id"] for i in menu(db, session["restaurant_id"])}
                order = order_view(db, session["last_order_id"]) if session["last_order_id"] else None
                live = {"table_number": session["table_number"], "language": session["language"],
                        "state": session["state"], "cart": inspection.cart_view(cart(db, sid), names),
                        "last_order": {k: order[k] for k in ("number", "status", "total_paise", "created_at",
                                                             "updated_at")} if order else None}
        live = live and {**live, "staff_request": staff_request_state(sid)}
        return {"session_id": sid, "live": live, "events": events,
                "configuration": {"profile": settings.profile, "intelligence": settings.intelligence, "confirmation_mode":
                                  settings.confirmation_mode, "cloud_ready": cloud_ready()}}

    @api.get("/staff-requests")
    def staff_requests(request: Request):
        require(request, "staff_requests")
        with connection(settings.database) as db:
            return open_staff_requests(db)

    @api.post("/staff-requests/{request_id}/attend")
    def attend_staff_request(request: Request, request_id: int):
        user = require(request, "staff_requests")
        with connection(settings.database, write=True) as db:
            result = attend_staff(db, request_id, user["username"])
            if result is None:
                raise HTTPException(404, "Staff request could not be found.")
            return result

    @api.post("/staff-requests/{request_id}/resolve")
    def resolve_staff_request(request: Request, request_id: int):
        user = require(request, "staff_requests")
        with connection(settings.database, write=True) as db:
            result = resolve_staff(db, request_id, user["username"])
            if result is None:
                raise HTTPException(404, "Staff request could not be found.")
            return result

    @api.get("/admin/menu")
    def admin_menu(request: Request):
        require(request, "menu:read")
        return restaurant_menu(1, archived=True)

    @api.patch("/admin/menu/{item_id}")
    def edit_menu(request: Request, item_id: ItemId, body: MenuChange):
        values = body.model_dump(exclude_none=True)
        # Kitchen staff may mark dishes (un)available; names, descriptions and prices are administrator-only.
        require(request, "menu:availability" if set(values) <= {"available"} else "menu:edit")
        with connection(settings.database, write=True) as db:
            current = next((i for i in menu(db, archived=True) if i["id"] == item_id), None)
            if not current:
                raise HTTPException(404, "Menu item could not be found.")
            if "names" in values:
                stored = json.loads(db.execute("SELECT names FROM menu_items WHERE id=?", (item_id,)).fetchone()[0])
                names = {**stored, **values["names"]}
                values["names"] = json.dumps(names, ensure_ascii=False)
                db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?,?)",
                               [(item_id, name) for name in names.values()])
            if "category" in values and not db.execute("SELECT 1 FROM menu_categories WHERE id=? AND restaurant_id=1",
                                                       (values["category"],)).fetchone():
                raise HTTPException(422, "Choose one of the restaurant's categories.")
            if "diet" in values:
                values["vegetarian"] = int(values["diet"] == "veg")
            if "aliases" in values:
                db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?,?)",
                               [(item_id, alias) for alias in values.pop("aliases")])
            for key in ("ingredients", "allergens", "customizations"):
                if key in values:
                    values[key] = "|".join(dict.fromkeys(values[key]))
            for key in ("nutrition", "food_info"):
                if key in values:
                    values[key] = metadata_json(getattr(body, key))
            for key in ("tags", "meal_periods", "serving_hours"):
                if key in values:
                    values[key] = "|".join(dict.fromkeys(values[key])) if key != "serving_hours" else ",".join(values[key])
            for pairing in [t.removeprefix("pairs:") for t in body.tags or [] if t.startswith("pairs:")]:
                if not any(i["id"] == pairing for i in menu(db)):
                    raise HTTPException(422, f"Pairing {pairing!r} is not a menu item.")
            if current["archived"] and values.get("available"):
                raise HTTPException(409, "Restore this dish before making it available.")
            # Column names originate solely from the validated schema. A price change applies to carts at review
            # (ordering.review_cart re-reads it); orders already placed keep the price they were placed at.
            for key, value in values.items():
                db.execute(f"UPDATE menu_items SET {key}=? WHERE id=?", (value, item_id))
            menu_changed()
            return next(i for i in menu(db, archived=True) if i["id"] == item_id)

    def metadata_json(model):
        """Stored JSON for nutrition / food facts: only values actually given (absent = unknown), stamped with the date."""
        data = model.model_dump(exclude_none=True)
        data = {k: v for k, v in data.items() if v not in ([], {}, "")}
        if len(data) > 1 or (data and "quality" not in data):
            data["updated_at"] = datetime.now(timezone.utc).date().isoformat()
        return json.dumps(data, ensure_ascii=False) if set(data) - {"quality", "updated_at"} else "{}"

    def menu_changed():
        """Every reader of the menu queries the database per turn; the only menu-dependent cache is the advisor's
        two-minute reading cache, which is cleared so no reading made against the previous menu is reused."""
        if advisor is not None:
            advisor.cache.clear()

    def dish_id(db, name):
        base = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
                      .lower()).strip("-")[:50] or "dish"
        key, n = base, 2
        while db.execute("SELECT 1 FROM menu_items WHERE id=?", (key,)).fetchone():
            key, n = f"{base}-{n}", n + 1
        return key

    @api.post("/admin/menu", status_code=201)
    def create_dish(request: Request, body: NewDish):
        """Add a dish (administrators). It is ordered by voice, searched, recommended and sent to the kitchen like
        every other dish from the next request on: nothing is retrained, rebuilt or restarted."""
        require(request, "menu:edit")
        with connection(settings.database, write=True) as db:
            if not db.execute("SELECT 1 FROM menu_categories WHERE id=? AND restaurant_id=1",
                              (body.category,)).fetchone():
                raise HTTPException(422, "Choose one of the restaurant's categories.")
            taken = {normalize(a) for (a,) in db.execute("SELECT alias FROM menu_item_aliases")}
            if normalize(body.name) in taken:
                raise HTTPException(409, "A dish with this name is already on the menu.")
            key = dish_id(db, body.name)
            names = {**body.names, "en-IN": body.name}
            db.execute("""INSERT INTO menu_items (id, restaurant_id, category, names, description, price_paise,
                       vegetarian, available, ingredients, allergens, customizations, tags, meal_periods, diet,
                       nutrition, food_info)
                       VALUES (?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (key, body.category, json.dumps(names, ensure_ascii=False), body.description,
                        body.price_paise, int(body.diet == "veg"), int(body.available),
                        "|".join(dict.fromkeys(body.ingredients)), "|".join(dict.fromkeys(body.allergens)),
                        "|".join(dict.fromkeys(body.customizations)), "|".join(dict.fromkeys(body.tags)),
                        "|".join(dict.fromkeys(body.meal_periods)), body.diet or "",
                        metadata_json(body.nutrition) if body.nutrition else "",
                        metadata_json(body.food_info) if body.food_info else ""))
            db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?,?)",
                           [(key, alias) for alias in dict.fromkeys([*names.values(), *body.aliases])])
            menu_changed()
            return next(i for i in menu(db, archived=True) if i["id"] == key)

    @api.post("/admin/menu/{item_id}/archive")
    def archive_dish(request: Request, item_id: ItemId):
        """Take a dish off the menu without deleting it: past orders keep their names and prices."""
        require(request, "menu:edit")
        with connection(settings.database, write=True) as db:
            if not db.execute("UPDATE menu_items SET archived=1, available=0 WHERE id=?", (item_id,)).rowcount:
                raise HTTPException(404, "Menu item could not be found.")
            menu_changed()
            return next(i for i in menu(db, archived=True) if i["id"] == item_id)

    @api.post("/admin/menu/{item_id}/restore")
    def restore_dish(request: Request, item_id: ItemId):
        require(request, "menu:edit")
        with connection(settings.database, write=True) as db:
            if not db.execute("UPDATE menu_items SET archived=0, available=1 WHERE id=?", (item_id,)).rowcount:
                raise HTTPException(404, "Menu item could not be found.")
            menu_changed()
            return next(i for i in menu(db, archived=True) if i["id"] == item_id)

    @api.delete("/admin/menu/{item_id}", status_code=204)
    def delete_dish(request: Request, item_id: ItemId):
        """Delete a dish that was never ordered and is in no cart (a typo, a test). Anything else is archived."""
        require(request, "menu:edit")
        with connection(settings.database, write=True) as db:
            if not db.execute("SELECT 1 FROM menu_items WHERE id=?", (item_id,)).fetchone():
                raise HTTPException(404, "Menu item could not be found.")
            if db.execute("""SELECT 1 FROM order_items WHERE item_id=? UNION ALL
                          SELECT 1 FROM cart_items WHERE item_id=? LIMIT 1""", (item_id, item_id)).fetchone():
                raise HTTPException(409, "This dish has been ordered or is in a cart. Archive it instead.")
            db.execute("DELETE FROM menu_item_aliases WHERE item_id=?", (item_id,))
            db.execute("DELETE FROM menu_items WHERE id=?", (item_id,))
            menu_changed()

    @api.get("/admin/restaurant")
    def restaurant_settings(request: Request):
        require(request, "menu:read")
        with connection(settings.database) as db:
            zone, periods = clocks.settings_row(db)
            local = clocks.local_time(db, clocks.resolve(clock, db))
            return {"timezone": zone, "meal_periods": periods, "now": local.describe(),
                    "languages": registry.describe(enabled_languages(db), cloud_ready())}

    @api.put("/admin/restaurant")
    def change_restaurant_settings(request: Request, body: RestaurantSettings):
        """Restaurant timezone and meal periods (administrators). Times are restaurant-local; ends exclusive."""
        require(request, "menu:edit")
        with connection(settings.database, write=True) as db:
            zone, periods = clocks.settings_row(db)
            if body.timezone is not None:
                try:
                    ZoneInfo(body.timezone)
                except (ZoneInfoNotFoundError, ValueError):
                    raise HTTPException(422, "Unknown timezone; use an IANA name such as Asia/Kolkata.") from None
                zone = body.timezone
            if body.meal_periods is not None:
                try:
                    periods = clocks.validate_periods([p.model_dump() for p in body.meal_periods])
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
            db.execute("""INSERT INTO restaurant_settings (restaurant_id, timezone, meal_periods) VALUES (1, ?, ?)
                          ON CONFLICT(restaurant_id) DO UPDATE SET timezone=excluded.timezone,
                          meal_periods=excluded.meal_periods""", (zone, json.dumps(periods)))
            if body.languages is not None:
                chosen = [code for code in body.languages if code in registry.REGISTRY]
                if "en-IN" not in chosen:
                    raise HTTPException(422, "English must stay enabled: it is the fallback language.")
                db.execute("UPDATE restaurant_settings SET languages=? WHERE restaurant_id=1", (",".join(chosen),))
        return restaurant_settings(request)

    @api.get("/admin/analytics")
    def restaurant_analytics(request: Request, range: str = "today", start: str | None = Query(None, alias="from"),
                             end: str | None = Query(None, alias="to"), preview: bool = False):
        """Owner analytics (docs/ANALYTICS.md): administrators only, this restaurant's records only, computed directly
        from the database (no model call). ``preview`` uses a labelled in-memory sample, never the real records."""
        require(request, "analytics:read")
        restaurant = 1  # Staff accounts belong to this deployment's restaurant (docs/SECURITY.md).
        with connection(settings.database) as db:
            try:
                if preview:
                    sample = analytics.preview_db(db, restaurant)
                    try:
                        return analytics.compute(sample, restaurant, range, start, end,
                                                 budget_rupees=settings.sarvam_budget_rupees if settings.sarvam_key
                                                 else 0,
                                                 session_hours=settings.session_hours, preview=True)
                    finally:
                        sample.close()
                return analytics.compute(db, restaurant, range, start, end,
                                         budget_rupees=settings.sarvam_budget_rupees if settings.sarvam_key else 0,
                                         session_hours=settings.session_hours)
            except analytics.RangeError as exc:
                raise HTTPException(422, str(exc)) from exc

    @api.get("/admin/summary")
    def admin_summary(request: Request):
        require(request, "summary")
        with connection(settings.database) as db:
            counts = {row["status"]: row["n"] for row in db.execute("SELECT status,COUNT(*) n FROM orders GROUP BY status")}
            value = db.execute("SELECT COALESCE(SUM(total_paise),0) FROM orders WHERE status<>'CANCELLED'").fetchone()[0]
            recent = [order_view(db, r["id"]) for r in db.execute("SELECT id FROM orders ORDER BY created_at DESC LIMIT 10")]
            return {"status_counts": counts, "confirmed_count": sum(n for s, n in counts.items() if s != "CANCELLED"),
                    "confirmed_value_paise": value, "recent_orders": recent}

    # --- Screenless table devices (docs/DEVICE_MODE.md) -------------------------------------------

    def require_device(db, request):
        device = devices.authenticate(db, bearer(request))
        if device is None:
            raise HTTPException(401, "This device is not registered or has been revoked.")
        return device

    def device_session(db, device):
        """The device's current session at its assigned table, opening a fresh one when needed."""
        if device["table_number"] is None:
            raise HTTPException(409, "This device has not been assigned to a table yet.")
        if device["session_id"]:
            row = db.execute("SELECT * FROM customer_sessions WHERE id=?", (device["session_id"],)).fetchone()
            if row and row["table_number"] == device["table_number"] and not session_expired(row, settings.session_hours):
                return device["session_id"]
        sid = open_session(db, device["restaurant_id"], device["table_number"], device["language"])
        db.execute("UPDATE devices SET session_id=? WHERE id=?", (sid, device["id"]))
        return sid

    def device_view(result, sid, transcript):
        view = {"session_id": sid, "transcript": transcript, "intent": result.get("intent"),
                "assistant_message": result.get("assistant_message"), "speech_text": result.get("speech_text"),
                "language": result.get("language"), "speech_language": result.get("speech_language"),
                "requires_clarification": result.get("requires_clarification", False),
                "cart": {"items": [{"item_id": i["item_id"], "quantity": i["quantity"], "instruction": i["instruction"]}
                                   for i in result.get("cart", {}).get("items", [])],
                         "total_paise": result.get("cart", {}).get("total_paise", 0),
                         "requires_confirmation": result.get("cart", {}).get("requires_confirmation", False),
                         "confirmation_state": result.get("cart", {}).get("confirmation_state")},
                "order": ({"number": result["order"]["number"], "status": result["order"]["status"]}
                          if result.get("order") else None),
                "dispatch": result.get("dispatch")}
        view["cue"] = devices.cue(result)
        return view

    def review_state(db, sid):
        """What a device needs to arm its confirmation gesture: the public id of the current review (a hash of
        the private challenge), and how long the gesture stays valid. None when nothing awaits consent."""
        session = db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()
        context = json.loads(session["context"]) if session else {}
        challenge = context.get("review_challenge")
        if not challenge or not cart(db, sid)["requires_confirmation"]:
            return None
        remaining = settings.gesture_seconds - (time.time() - context.get("review_issued_at", 0))
        return {"review_id": devices.review_id(challenge), "gesture": "confirm_triple_press",
                "cancel_gesture": "cancel_double_press", "expires_in": max(0, round(remaining)),
                "playback_until": context.get("review_playback_until")}

    def remember_playback(sid, seconds):
        """Record when the spoken review finishes playing, so consent heard before then is not trusted."""
        with connection(settings.database, write=True) as db:
            row = db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()
            context = json.loads(row["context"])
            if context.get("review_challenge"):
                context["review_playback_until"] = time.time() + seconds
                db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), sid))

    async def speak_result(result, sid, speak):
        """Attach the spoken reply (and, during a review, the gesture hint) and remember its playback time."""
        if result.get("confirmation") and settings.spoken_dispatch != "button":
            hint, _ = await in_customer_language(message(result.get("language") or "en-IN", "review_device_hint"),
                                                 result.get("speech_language") or result.get("language") or "en-IN")
            result = {**result, "speech_text": f'{result.get("speech_text") or result["assistant_message"]} {hint}'}
        seconds = 0.0
        if speak and result.get("assistant_message"):
            spoken = result.get("speech_text") or result["assistant_message"]
            wav = await app.state.synthesis.render(spoken, result.get("speech_language") or result.get("language")
                                                   or "en-IN")
            if wav:
                seconds = wav_seconds(wav)
                result = {**result, "audio_wav_base64": base64.b64encode(wav).decode()}
        if result.get("confirmation") and seconds:
            remember_playback(sid, seconds)
        if result.get("dispatch") and seconds and result.get("state") != "pending":
            with connection(settings.database, write=True) as db:
                current = cart(db, sid)
                if current.get("hold_id") and current["hold_id"] == result["dispatch"].get("hold_id"):
                    db.execute("UPDATE carts SET dispatch_at=? WHERE session_id=?",
                               (time.time() + seconds + settings.dispatch_hold_seconds, sid))
                    result = {**result, "dispatch": {**result["dispatch"],
                                                     "seconds": round(seconds + settings.dispatch_hold_seconds, 1),
                                                     "announcement_seconds": round(seconds, 1)}}
                else:
                    result = {**result, "dispatch": None}
        return result

    @api.post("/devices", status_code=201)
    def register_device(request: Request, body: DeviceIn):
        require(request, "devices:manage")
        with connection(settings.database, write=True) as db:
            if body.table_number is not None and not db.execute(
                    "SELECT 1 FROM tables WHERE restaurant_id=1 AND number=?", (body.table_number,)).fetchone():
                raise HTTPException(404, "This demo table does not exist. Choose a table from 1 to 12.")
            device_id, token = devices.register(db, body.name, body.table_number, body.language)
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
            # The token is shown exactly once; only its hash is stored.
            return {**devices.view(row), "token": token}

    @api.get("/devices")
    def list_devices(request: Request):
        require(request, "devices:manage")
        with connection(settings.database) as db:
            return [devices.view(r) for r in db.execute("SELECT * FROM devices ORDER BY created_at")]

    @api.patch("/devices/{device_id}")
    def change_device(request: Request, device_id: UUID, body: DeviceChange):
        require(request, "devices:manage")
        with connection(settings.database, write=True) as db:
            row = db.execute("SELECT * FROM devices WHERE id=?", (str(device_id),)).fetchone()
            if row is None:
                raise HTTPException(404, "Device could not be found.")
            if body.table_number is not None:
                if not db.execute("SELECT 1 FROM tables WHERE restaurant_id=? AND number=?",
                                  (row["restaurant_id"], body.table_number)).fetchone():
                    raise HTTPException(404, "This demo table does not exist. Choose a table from 1 to 12.")
                devices.assign(db, row["id"], body.table_number)
            if body.language is not None:
                db.execute("UPDATE devices SET language=? WHERE id=?", (body.language, row["id"]))
            return devices.view(db.execute("SELECT * FROM devices WHERE id=?", (row["id"],)).fetchone())

    @api.post("/devices/{device_id}/revoke")
    def revoke_device(request: Request, device_id: UUID):
        require(request, "devices:manage")
        with connection(settings.database, write=True) as db:
            if not db.execute("SELECT 1 FROM devices WHERE id=?", (str(device_id),)).fetchone():
                raise HTTPException(404, "Device could not be found.")
            devices.revoke(db, str(device_id))
            return devices.view(db.execute("SELECT * FROM devices WHERE id=?", (str(device_id),)).fetchone())

    @api.post("/devices/{device_id}/new-party")
    def staff_new_party(request: Request, device_id: UUID):
        """Service staff clearing a table for the next party: the device's next turn starts a fresh session."""
        require(request, "devices:reset")
        with connection(settings.database, write=True) as db:
            if not db.execute("SELECT 1 FROM devices WHERE id=?", (str(device_id),)).fetchone():
                raise HTTPException(404, "Device could not be found.")
            db.execute("UPDATE devices SET session_id=NULL, last_request_id=NULL, last_response=NULL WHERE id=?",
                       (str(device_id),))
            return devices.view(db.execute("SELECT * FROM devices WHERE id=?", (str(device_id),)).fetchone())

    @api.post("/device/new-party")
    def device_new_party(request: Request):
        """Staff or the device's own reset button: the next turn starts a fresh session at the same table."""
        with connection(settings.database, write=True) as db:
            device = require_device(db, request)
            db.execute("UPDATE devices SET session_id=NULL, last_request_id=NULL, last_response=NULL WHERE id=?",
                       (device["id"],))
            return {"cue": "done", "table_number": device["table_number"]}

    @api.post("/device/dispatch")
    async def device_dispatch(request: Request, speak: bool = False):
        """Called by the device when a hold's stop window ends: places the held order if it is due (the server
        also does this by itself) and returns what to say. Safe to repeat."""
        with connection(settings.database, write=True) as db:
            device = require_device(db, request)
            sid = device_session(db, device)
            status = dispatch_status(db, sid)
        status = await localized_dispatch(status)
        order = status["order"]
        result = {"session_id": sid, "state": status["state"], "assistant_message": status["assistant_message"],
                  "speech_text": status["speech_text"], "speech_language": status["speech_language"],
                  "language": status["language"],
                  "dispatch": status["dispatch"], "cue": "ordered" if status["state"] == "placed" else "done",
                  "order": {"number": order["number"], "status": order["status"]} if order else None}
        return await speak_result(result, sid, speak) if status["assistant_message"] else result

    @api.post("/device/dispatch/recording")
    def device_recording(request: Request, body: RecordingIn):
        with connection(settings.database, write=True) as db:
            device = require_device(db, request)
            return begin_recording(db, device_session(db, device), body)

    @api.get("/device/state")
    def device_state(request: Request):
        """Recovery after a reboot or dropped connection: the authoritative state, read from SQLite."""
        with connection(settings.database, write=True) as db:
            device = require_device(db, request)
            sid = device_session(db, device)
            current = cart(db, sid)
            placed = db.execute("SELECT id FROM orders WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
                                (sid,)).fetchone()
            order = order_view(db, placed["id"]) if placed else None
            return {"device": devices.view(db.execute("SELECT * FROM devices WHERE id=?", (device["id"],)).fetchone()),
                    "session_id": sid, "last_request_id": device["last_request_id"],
                    "cart": {"items": [{"item_id": i["item_id"], "quantity": i["quantity"],
                                        "instruction": i["instruction"]} for i in current["items"]],
                             "total_paise": current["total_paise"],
                             "requires_confirmation": current["requires_confirmation"],
                             "confirmation_state": current.get("confirmation_state")},
                    "order": {"number": order["number"], "status": order["status"]} if order else None,
                    "confirmation": review_state(db, sid),
                    "dispatch": {"seconds": current["dispatch_in"], "hold_id": current.get("hold_id")}
                    if "dispatch_in" in current else None}

    @api.post("/device/turn")
    async def device_turn(request: Request, request_id: Annotated[UUID, Form()],
                          audio: Annotated[UploadFile | None, File()] = None,
                          text: Annotated[str | None, Form(max_length=500)] = None,
                          interruption_id: Annotated[UUID | None, Form()] = None,
                          speak: Annotated[bool, Form()] = False):
        """One spoken turn: transcription, conversation and (optionally) the spoken reply, in one round trip.
        The consent receipt never leaves the server. Typed text from a device is treated like browser speech:
        it can build a cart but can never confirm an order."""
        try:
            contents = await audio.read(audio_limit + 1) if audio is not None else None
        finally:
            if audio is not None:
                await audio.close()
        if (contents is None) == (not text):
            raise HTTPException(422, "Send either audio or text.")
        key = str(request_id)
        with connection(settings.database, write=True) as db:
            device = require_device(db, request)
            if (hit := devices.cached(device, key)) is not None:
                return {**hit, "replayed": True}
            sid = device_session(db, device)
            language = None if device["language"] == "auto" else device["language"]
            playing = json.loads(db.execute("SELECT context FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0]
                                 ).get("review_playback_until", 0) > time.time()
        try:
            if contents is not None:
                heard = await hear_recording(contents, None, UUID(sid), str(interruption_id) if interruption_id else None,
                                             allow_consent=not playing)
                if heard.get("interruption_id") and heard.get("needs_review"):
                    with connection(settings.database) as db:
                        locale = require_session(db, sid, settings.session_hours)["language"]
                    raise SpeechProblem(422, "interruption_review", message(locale, "interruption_review"), locale)
                source, transcript = "local", heard["transcript"]
            else:
                heard, source, transcript = {}, "browser", text.strip()
            body = ConversationIn(session_id=sid, text=transcript, language=language, source=source,
                                  spoken_language=heard.get("language"), request_id=request_id,
                                  confirmation_receipt=heard.get("confirmation_receipt"),
                                  interruption_id=heard.get("interruption_id"))
            # Two recognisers disagreed (improved hybrid): this turn may ask, never change the cart.
            tentative = bool(heard.get("needs_review") and (heard.get("diagnostics") or {}).get("second_opinion"))
            result = device_view(await respond_advised(body, None, "device", tentative), sid, transcript)
        except SpeechProblem as exc:
            # Spoken, not shown: a screenless customer must hear what went wrong and what to do next.
            # Nothing changed, so this is not cached and the customer can simply try again.
            spoken = str(exc)
            if exc.code in {"uncertain_confirmation", "consent_overlap", "consent_recheck"}:
                with connection(settings.database) as db:
                    locale = db.execute("SELECT language FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0]
                key = exc.code + "_device"
                spoken = message(language or locale, "consent_during_playback" if playing else key)
                exc.language = language or locale
            if exc.language is None:
                with connection(settings.database) as db:
                    exc.language = db.execute("SELECT language FROM customer_sessions WHERE id=?", (sid,)).fetchone()[0]
            if interruption_id is not None and exc.code != "interruption_review":
                spoken = message(exc.language, "interruption_review") + " " + spoken
            spoken, _ = await in_customer_language(spoken, exc.language)
            return {"session_id": sid, "error": exc.code, "assistant_message": spoken, "cue": "error",
                    "transcript": locals().get("transcript")}
        except HTTPException as exc:
            if exc.status_code == 409:
                with connection(settings.database) as db:
                    row = db.execute("SELECT * FROM devices WHERE id=?", (device["id"],)).fetchone()
                    if (hit := devices.cached(row, key)) is not None:
                        return {**hit, "replayed": True}
            raise
        with connection(settings.database) as db:
            result["confirmation"] = review_state(db, sid)
        result = await speak_result(result, sid, speak)
        with connection(settings.database, write=True) as db:
            devices.remember(db, device["id"], key, {k: v for k, v in result.items() if k != "audio_wav_base64"})
        return result

    @api.post("/device/gesture")
    async def device_gesture(request: Request, body: DeviceGesture):
        """A deliberate physical action on the table device (docs/DEVICE_MODE.md, "Confirmation gesture").

        Confirm gestures place the order only if: the device is authenticated and assigned; its own session has
        a review awaiting consent; ``review_id`` names that exact review (any cart change replaces the review, so
        a gesture for an older cart can never apply); the spoken review has finished playing; and the gesture
        arrives within CONFIRM_GESTURE_SECONDS. Retries with the same ``request_id`` replay the stored response;
        finalization itself stays idempotent per cart version. The server cannot see the button: it trusts the
        authenticated device to report only a deliberate gesture, never an ordinary push-to-talk press."""
        key = str(body.request_id)
        with connection(settings.database, write=True) as db:
            device = require_device(db, request)
            if (hit := devices.cached(device, key)) is not None:
                return {**hit, "replayed": True}
            sid = device_session(db, device)
            session = db.execute("SELECT * FROM customer_sessions WHERE id=?", (sid,)).fetchone()
            context = json.loads(session["context"])
            state = review_state(db, sid)

        async def refuse(code):
            spoken, _ = await in_customer_language(message(session["language"], code), session["language"])
            return JSONResponse({"code": code, "detail": spoken, "assistant_message": spoken, "cue": "error",
                                 "session_id": sid, "confirmation": state}, status_code=409)

        if body.gesture == "cancel_double_press":
            if state is None:
                # No review: a double press right after a held order was dispatched cancels it while the kitchen
                # has not accepted it (stop_dispatch); otherwise there is nothing to cancel.
                with connection(settings.database, write=True) as db:
                    stopped = stop_dispatch(db, sid)
                if stopped["state"] not in {"cancelled", "order_cancel_too_late"}:
                    return await refuse("gesture_no_review")
                stopped = await localized_dispatch(stopped)
                result = {"session_id": sid, "assistant_message": stopped["assistant_message"],
                          "speech_text": stopped["speech_text"], "speech_language": stopped["speech_language"],
                          "cue": "done", "language": stopped["language"],
                          "order": {"number": stopped["order"]["number"], "status": stopped["order"]["status"]}}
                result = await speak_result(result, sid, body.speak)
                with connection(settings.database, write=True) as db:
                    devices.remember(db, device["id"], key, {k: v for k, v in result.items() if k != "audio_wav_base64"})
                return result
            consent, text = "gesture_cancel", "cancel confirmation"
        else:
            if state is None:
                return await refuse("gesture_no_review")
            if body.review_id != state["review_id"]:
                return await refuse("gesture_stale_review")
            if time.time() - context.get("review_issued_at", 0) > settings.gesture_seconds:
                return await refuse("gesture_expired")
            # 2 s of tolerance for clock skew between the server's estimate and the device's speaker. (Spoken
            # consent has no tolerance: there the risk is the device hearing its own voice.)
            if context.get("review_playback_until", 0) - 2 > time.time():
                return await refuse("gesture_during_playback")
            consent, text = "gesture", "yes confirm"
        conversation = ConversationIn(session_id=sid, text=text, language=session["language"], source="text",
                                      request_id=body.request_id)
        try:
            result = device_view(await respond_advised(conversation, consent, "device"), sid,
                                 f"<{body.gesture}>")
        except HTTPException as exc:
            if exc.status_code == 409:
                with connection(settings.database) as db:
                    row = db.execute("SELECT * FROM devices WHERE id=?", (device["id"],)).fetchone()
                    if (hit := devices.cached(row, key)) is not None:
                        return {**hit, "replayed": True}
            raise
        with connection(settings.database) as db:
            result["confirmation"] = review_state(db, sid)
        result = await speak_result(result, sid, body.speak)
        with connection(settings.database, write=True) as db:
            devices.remember(db, device["id"], key, {k: v for k, v in result.items() if k != "audio_wav_base64"})
        return result

    app.include_router(api)
    if (settings.frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=settings.frontend / "assets"), name="assets")

    @app.get("/masala-dosa.jpg", include_in_schema=False)
    def hero_image():
        image = settings.frontend / "masala-dosa.jpg"
        if not image.is_file():
            raise HTTPException(404, "Image unavailable.")
        return FileResponse(image)

    @app.get("/", include_in_schema=False)
    @app.get("/kitchen", include_in_schema=False)
    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/{section}", include_in_schema=False)
    @app.get("/about", include_in_schema=False)
    @app.get("/device", include_in_schema=False)
    @app.get("/inspect", include_in_schema=False)
    @app.get("/order/{order_id}", include_in_schema=False)
    def frontend(order_id: str | None = None, section: str | None = None):
        index = settings.frontend / "index.html"
        if not index.is_file():
            raise HTTPException(503, "Frontend is not built. Run npm run build or use the Vite dev server.")
        return FileResponse(index)

    return app


app = create_app()
