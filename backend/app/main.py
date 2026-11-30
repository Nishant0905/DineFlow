import json
import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings
from .consent import issue, verifies
from .conversation import converse
from .language import message
from .locale import resolve_locale
from .understanding import DEFAULT_PROVIDER, VOCABULARY, normalize
from .database import connection, initialize, menu, now
from .ordering import OrderProblem, add, cart, invalidate, order_view, set_line, update_status
from .schemas import CartAdd, CartChange, ConversationIn, ItemId, LanguageMode, MenuChange, SessionIn, SessionLanguage, StatusChange, SynthesisIn
from .speech import LocalWhisper, SpeechProblem
from .synthesis import LocalSynthesis


def error(status, code, detail):
    return JSONResponse({"code": code, "detail": detail}, status_code=status)


class RequestLimit:
    def __init__(self, app, audio_limit):
        self.app, self.audio_limit = app, audio_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH", "PUT"}:
            return await self.app(scope, receive, send)
        limit = self.audio_limit + 16384 if scope["path"] == "/api/v1/speech/transcribe" else 16384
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


def require_session(db, sid):
    session = db.execute("SELECT * FROM customer_sessions WHERE id=?", (sid,)).fetchone()
    if not session:
        raise HTTPException(404, "Session could not be found.")
    return session


def create_app(settings=None, provider_factory=LocalWhisper, intent_provider=DEFAULT_PROVIDER):
    settings = settings or Settings()
    audio_limit = settings.max_mb * 1024 * 1024
    consent_secret = secrets.token_bytes(32)

    @asynccontextmanager
    async def lifespan(app):
        initialize(settings.database)
        app.state.speech = provider_factory(settings)
        app.state.synthesis = LocalSynthesis()
        await app.state.speech.start()
        try:
            yield
        finally:
            await app.state.speech.close()

    app = FastAPI(title="DineFlow API", version="0.2.0", lifespan=lifespan)
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                           allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                           allow_headers=["Content-Type"])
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
        return error(exc.status, exc.code, str(exc))

    @app.get("/health")
    @api.get("/health")
    def health(request: Request):
        with connection(settings.database) as db:
            db.execute("SELECT 1 FROM restaurants").fetchone()
        return {"status": "ok", "speech": request.app.state.speech.capability()}

    @api.get("/capabilities")
    def capabilities(request: Request):
        return {"speech": request.app.state.speech.capability(), "languages": ["en-IN", "hi-IN", "kn-IN"],
                "synthesis": request.app.state.synthesis.capability(),
                "max_audio_seconds": settings.max_seconds, "max_audio_bytes": audio_limit}

    @api.get("/restaurants")
    def restaurants():
        with connection(settings.database) as db:
            return [dict(r) for r in db.execute("SELECT * FROM restaurants")]

    @api.get("/restaurants/{restaurant_id}/menu")
    def restaurant_menu(restaurant_id: int):
        with connection(settings.database) as db:
            rows = db.execute("SELECT id,names FROM menu_categories WHERE restaurant_id=?", (restaurant_id,)).fetchall()
            if not rows:
                raise HTTPException(404, "Restaurant could not be found.")
            return {"categories": [{"id": r["id"], "names": json.loads(r["names"])} for r in rows],
                    "items": menu(db, restaurant_id)}

    @api.post("/sessions", status_code=201)
    def create_session(body: SessionIn):
        sid = str(uuid4())
        with connection(settings.database, write=True) as db:
            if not db.execute("SELECT 1 FROM tables WHERE restaurant_id=? AND number=?",
                              (body.restaurant_id, body.table_number)).fetchone():
                raise HTTPException(404, "This demo table does not exist. Choose a table from 1 to 12.")
            db.execute("""INSERT INTO customer_sessions(id,restaurant_id,table_number,language,created_at,context)
                       VALUES (?,?,?,?,?,?)""", (sid, body.restaurant_id, body.table_number,
                                                "en-IN" if body.language == "auto" else body.language, now(),
                                                json.dumps({"language_mode": body.language})))
            db.execute("INSERT INTO carts(session_id) VALUES (?)", (sid,))
            return {"session_id": sid, "table_number": body.table_number, "language": body.language, "cart": cart(db, sid)}

    @api.patch("/sessions/{session_id}/language")
    def change_language(session_id: UUID, body: SessionLanguage):
        sid = str(session_id)
        with connection(settings.database, write=True) as db:
            session = require_session(db, sid)
            context = json.loads(session["context"])
            context["language_mode"] = body.language
            context.pop("spoken_override", None)
            locale = session["language"] if body.language == "auto" else body.language
            db.execute("UPDATE customer_sessions SET language=?,context=? WHERE id=?", (locale, json.dumps(context), sid))
        return {"language": body.language}

    @api.post("/speech/transcribe")
    async def transcribe(request: Request, audio: Annotated[UploadFile, File()],
                         language: Annotated[LanguageMode | None, Form()] = None,
                         session_id: Annotated[UUID | None, Form()] = None,
                         diagnostics: Annotated[bool, Form()] = False):
        try:
            previous = "en-IN"
            challenge = None
            if session_id is not None:
                with connection(settings.database) as db:
                    session = require_session(db, str(session_id))
                    previous = session["language"]
                    context = json.loads(session["context"])
                    language = language or context.get("language_mode", previous)
                    if cart(db, str(session_id))["requires_confirmation"]:
                        challenge = context.get("review_challenge")
            language = language or "auto"
            contents = await audio.read(audio_limit + 1)
        finally:
            await audio.close()
        try:
            if len(contents) > audio_limit:
                raise SpeechProblem(413, "too_large", "This recording exceeds the upload limit.")
            if not contents:
                raise SpeechProblem(422, "no_speech", "The recording was empty.")
            result = await request.app.state.speech.transcribe(contents, language, review_pending=bool(challenge))
            if not diagnostics and not settings.language_diagnostics:
                result.pop("diagnostics", None)
            token = issue(consent_secret, str(session_id), challenge, result)
            if token:
                result["confirmation_receipt"] = token
            return result
        except SpeechProblem as exc:
            locale = previous if language == "auto" else language
            if locale != "en-IN":
                raise SpeechProblem(exc.status, exc.code, message(locale, exc.code)) from exc
            raise

    @api.post("/speech/synthesize")
    async def synthesize(request: Request, body: SynthesisIn):
        audio = await request.app.state.synthesis.render(body.text, body.language)
        if audio is None:
            raise SpeechProblem(503, "tts_unavailable", message(body.language, "tts_unavailable"))
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @api.post("/conversations/message")
    def conversation(body: ConversationIn):
        sid = str(body.session_id)
        with connection(settings.database, write=True) as db:
            session = require_session(db, sid)
            context = json.loads(session["context"])
            mode = body.language or context.get("language_mode", session["language"])
            reason, mixed = "override", False
            if mode == "auto":
                language, reason, mixed = resolve_locale(body.text, session["language"], body.spoken_language)
                if reason == "explicit_request":
                    context["spoken_override"] = language
                elif reason in {"native_script", "lexical"}:
                    context.pop("spoken_override", None)
                elif context.get("spoken_override"):
                    language, reason = context["spoken_override"], "spoken_preference"
            else:
                language = mode
            if (body.source != "text" and normalize(body.text) in VOCABULARY["confirm"] and (
                    body.source != "local" or not verifies(consent_secret, sid, context.get("review_challenge"),
                                                          body.text, body.confirmation_receipt))):
                raise SpeechProblem(422, "uncertain_confirmation", message(language, "uncertain_confirmation"))
            if body.request_id:
                receipts = context.setdefault("recent_requests", [])
                request_id = str(body.request_id)
                if request_id in receipts:
                    raise HTTPException(409, "This request was already applied. Refresh your cart.")
                context["recent_requests"] = [*receipts[-31:], request_id]
            result = converse(db, session, body.text, language, intent_provider, context=context,
                              locale_reason=reason, diagnostics=body.diagnostics)
            if body.diagnostics:
                result["diagnostics"]["locale"] = {"mode": mode, "reason": reason, "mixed": mixed,
                                                   "acoustic_decode": body.spoken_language}
            return result

    @api.get("/sessions/{session_id}/cart")
    def get_cart(session_id: UUID):
        sid = str(session_id)
        with connection(settings.database) as db:
            session = require_session(db, sid)
            return {**cart(db, sid), "state": session["state"], "table_number": session["table_number"], "language": session["language"],
                    "order": order_view(db, session["last_order_id"]) if session["last_order_id"] else None}

    @api.post("/sessions/{session_id}/cart/items", status_code=201)
    def add_to_cart(session_id: UUID, body: CartAdd):
        sid = str(session_id)
        with connection(settings.database, write=True) as db:
            session = require_session(db, sid)
            item = next((i for i in menu(db, session["restaurant_id"]) if i["id"] == body.item_id), None)
            if not item:
                raise HTTPException(404, "Menu item could not be found.")
            try:
                add(db, sid, item, body.quantity, body.instruction)
            except OrderProblem as exc:
                raise HTTPException(409, {"unavailable": "This item is unavailable.",
                                         "quantity": "Maximum quantity is 20 per preparation.",
                                         "unsupported_instruction": "That change is unavailable for this dish."}[str(exc)]) from exc
            return changed_cart(db, sid, item["id"])

    def changed_cart(db, sid, item_id):
        session = require_session(db, sid)
        context = json.loads(session["context"])
        context.pop("clarify", None)
        context["last_item"] = item_id
        db.execute("UPDATE customer_sessions SET context=? WHERE id=?", (json.dumps(context), sid))
        invalidate(db, sid)
        return cart(db, sid)

    def modify_line(session_id, line_id, quantity):
        sid = str(session_id)
        with connection(settings.database, write=True) as db:
            require_session(db, sid)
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
    def orders():
        with connection(settings.database) as db:
            ids = db.execute("""SELECT id FROM orders
                WHERE status NOT IN ('COMPLETED','CANCELLED')
                UNION ALL SELECT id FROM (SELECT id FROM orders WHERE status IN ('COMPLETED','CANCELLED')
                ORDER BY created_at DESC LIMIT 50)""").fetchall()
            return sorted((order_view(db, row["id"]) for row in ids), key=lambda o: o["created_at"], reverse=True)

    @api.get("/orders/{order_id}")
    def order(order_id: UUID):
        with connection(settings.database) as db:
            result = order_view(db, str(order_id))
            if not result:
                raise HTTPException(404, "Order could not be found.")
            return result

    @api.patch("/orders/{order_id}/status")
    def change_status(order_id: UUID, body: StatusChange):
        with connection(settings.database, write=True) as db:
            try:
                result = update_status(db, str(order_id), body.status)
            except OrderProblem as exc:
                raise HTTPException(409, str(exc)) from exc
            if not result:
                raise HTTPException(404, "Order could not be found.")
            return result

    @api.get("/admin/menu")
    def admin_menu():
        return restaurant_menu(1)

    @api.patch("/admin/menu/{item_id}")
    def edit_menu(item_id: ItemId, body: MenuChange):
        values = body.model_dump(exclude_none=True)
        with connection(settings.database, write=True) as db:
            current = next((i for i in menu(db) if i["id"] == item_id), None)
            if not current:
                raise HTTPException(404, "Menu item could not be found.")
            if "names" in values:
                names = {**current["names"], **values["names"]}
                values["names"] = json.dumps(names, ensure_ascii=False)
                db.executemany("INSERT OR IGNORE INTO menu_item_aliases VALUES (?,?)",
                               [(item_id, name) for name in names.values()])
            # Column names originate solely from the validated schema.
            for key, value in values.items():
                db.execute(f"UPDATE menu_items SET {key}=? WHERE id=?", (value, item_id))
            return next(i for i in menu(db) if i["id"] == item_id)

    @api.get("/admin/summary")
    def admin_summary():
        with connection(settings.database) as db:
            counts = {row["status"]: row["n"] for row in db.execute("SELECT status,COUNT(*) n FROM orders GROUP BY status")}
            value = db.execute("SELECT COALESCE(SUM(total_paise),0) FROM orders WHERE status<>'CANCELLED'").fetchone()[0]
            recent = [order_view(db, r["id"]) for r in db.execute("SELECT id FROM orders ORDER BY created_at DESC LIMIT 10")]
            return {"status_counts": counts, "confirmed_count": sum(n for s, n in counts.items() if s != "CANCELLED"),
                    "confirmed_value_paise": value, "recent_orders": recent}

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
    @app.get("/about", include_in_schema=False)
    @app.get("/order/{order_id}", include_in_schema=False)
    def frontend(order_id: str | None = None):
        index = settings.frontend / "index.html"
        if not index.is_file():
            raise HTTPException(503, "Frontend is not built. Run npm run build or use the Vite dev server.")
        return FileResponse(index)

    return app


app = create_app()
