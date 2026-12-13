"""Intelligence Inspector (docs/INTELLIGENCE_INSPECTOR.md): a per-session record of what actually happened on each
turn -- the transcript, how its language was routed, which layer interpreted it, the structured plan, what the
deterministic validation decided, what was committed to the database, which path (local or Sarvam) was used and
how long it took. For mentors and judges on an administrator screen; never shown to customers.

Rules this module keeps:
- Only real execution data. Every field is copied from the turn's own result/diagnostics or read back from SQLite
  after the turn committed; nothing is inferred, estimated or filled in. A field that was not produced is absent.
- Whitelisted fields only: no API keys, consent receipts, review challenges, audio or model prompts.
- In memory and bounded (a few dozen sessions x a few dozen events); nothing is written to disk, and a restart
  forgets it.
- Optional and non-blocking: callers wrap every call (``safely``); a failure here never reaches a customer turn.
"""
import logging
import threading
import time
from collections import OrderedDict, deque

log = logging.getLogger("dineflow.inspector")

# Engine definitions (docs/QUANTITY_SEMANTICS.md): ADD/REMOVE change a line BY an amount; CHANGE_QUANTITY sets its total.
SEMANTICS = {"ADD_ITEM": "relative (+)", "REMOVE_ITEM": "relative (-; no number = the whole line)",
             "CHANGE_QUANTITY": "absolute (=)", "MODIFY_ITEM": "preparation change"}


def safely(action, *args, **kwargs):
    """Run an inspector call; any failure is logged and swallowed so ordering is never interrupted."""
    try:
        return action(*args, **kwargs)
    except Exception:  # noqa: BLE001 -- diagnostics must never break a turn
        log.exception("Inspector recording failed (ignored)")
        return None


class Inspector:
    def __init__(self, enabled=False, sessions=40, events=60):
        self.enabled = bool(enabled)
        self._limit, self._events = sessions, events
        self._sessions = OrderedDict()
        self._lock = threading.Lock()

    def record(self, sid, kind, data, table=None):
        if not self.enabled or not sid:
            return
        with self._lock:
            entry = self._sessions.pop(sid, None) or {"session_id": sid, "table_number": table,
                                                      "events": deque(maxlen=self._events)}
            if table is not None:
                entry["table_number"] = table
            entry["events"].append({"kind": kind, "at": time.time(), **data})
            entry["updated"] = time.time()
            self._sessions[sid] = entry  # Most recently active last.
            while len(self._sessions) > self._limit:
                self._sessions.popitem(last=False)

    def sessions(self):
        with self._lock:
            return [{"session_id": e["session_id"], "table_number": e["table_number"], "updated": e["updated"],
                     "events": len(e["events"])} for e in reversed(self._sessions.values())]

    def events(self, sid):
        with self._lock:
            entry = self._sessions.get(sid)
            return list(entry["events"]) if entry else None

    def forget(self, sid):
        with self._lock:
            self._sessions.pop(sid, None)


def lines(current):
    """(item_id, instruction) -> quantity, for a committed cart read from the database."""
    return {(l["item_id"], l.get("instruction") or ""): l["quantity"] for l in (current or {}).get("items", [])}


def cart_view(current, names):
    if current is None:
        return None
    return {"version": current.get("version"), "total_paise": current.get("total_paise"),
            "requires_confirmation": bool(current.get("requires_confirmation")),
            "dispatch_in": current.get("dispatch_in"),
            "lines": [{"item_id": l["item_id"], "name": names.get(l["item_id"], l["item_id"]),
                       "quantity": l["quantity"], "instruction": l.get("instruction") or "",
                       "line_total_paise": l.get("line_total_paise")} for l in current.get("items", [])]}


def committed_changes(before, after, names):
    """The difference between the cart read before the turn and the cart read back after it committed."""
    if before is None or after is None:
        return None
    old, new = lines(before), lines(after)
    changes = []
    for key in sorted(set(old) | set(new)):
        was, now = old.get(key, 0), new.get(key, 0)
        if was != now:
            changes.append({"item_id": key[0], "name": names.get(key[0], key[0]), "instruction": key[1],
                            "before": was, "after": now, "delta": now - was})
    return changes


def plan_steps(plan, names):
    """The structured operations the interpretation proposed, with the engine's quantity semantics for each. A
    single-operation turn carries its operation as the plan's intent and references rather than as steps."""
    steps = []
    if not (plan or {}).get("steps") and (plan or {}).get("intent") in SEMANTICS:
        plan = {"steps": [{"operation": plan["intent"], "references": plan.get("references") or (),
                           "instruction": plan.get("instruction") or ""}]}
    for step in (plan or {}).get("steps") or ():
        for ref in step.get("references") or ():
            steps.append({"operation": step.get("operation"), "semantics": SEMANTICS.get(step.get("operation")),
                          "item_id": ref.get("item_id"), "name": names.get(ref.get("item_id"), ref.get("item_id")),
                          "quantity": ref.get("quantity"), "instruction": step.get("instruction") or ""})
    return steps


def group_view(g, names):
    """Group ordering's structured decision (docs/GROUP_ORDERING.md): extracted requirements, eligible candidates,
    deterministic exclusion reasons, proposed quantities and total, notes and allergy checks, and what was committed.
    Restrictions are kind and subject only; no diner identities exist to show."""
    if not g.get("activated"):
        return {"activated": False}
    name = lambda k: names.get(k, k)  # noqa: E731
    evidence = g.get("evidence") or {}
    req = g.get("request") or {}
    return {
        "activated": True, "kind": g.get("kind"), "source": g.get("source"),
        "group_size": req.get("size"), "budget_paise": g.get("budget_paise"), "budget_kind": req.get("budget_kind"),
        "cart_total_paise": g.get("cart_total_paise"),
        "diet_split": {k: req.get(k) for k in ("veg", "nonveg", "all_veg") if req.get(k)},
        "individual": req.get("individual") or [], "group_wide": req.get("group_wide") or [],
        "components": {k: req.get(k) for k in ("starters", "drinks", "drink_count", "dessert", "protein",
                                                "kcal_person", "kcal_total", "exclude", "cap_paise") if req.get(k)},
        "slots": evidence.get("slots") or [], "rules": evidence.get("rules") or [],
        "candidates": {k: [name(i) for i in v] for k, v in (evidence.get("candidates") or {}).items()},
        "excluded": [{"name": e.get("name") or name(e.get("item")), "for": e.get("for"), "why": e.get("why")}
                     for e in evidence.get("excluded") or ()][:20],
        "search": {"space": evidence.get("search_space"), "evaluated": evidence.get("evaluated"),
                   "cheapest_paise": evidence.get("cheapest_paise"), "infeasible": evidence.get("infeasible")},
        "plans": g.get("plans") or [], "revalidation": g.get("revalidation"),
        "committed": g.get("committed"), "nutrition": g.get("nutrition"),
    }


def dietary_view(d, names):
    """The dietary pathway's deterministic evidence (docs/DIETARY_INTELLIGENCE.md): whether it ran, what restrictions
    and constraints applied, candidates and why others were excluded, calculations, notes, allergy status. Restrictions
    are shown as kind and subject only (no free text); administrators only, like the rest of the Inspector."""
    if not d.get("activated") and not d.get("restrictions"):
        return {"activated": False}
    name = lambda k: names.get(k, k)  # noqa: E731
    return {
        "activated": bool(d.get("activated")), "kind": d.get("kind"),
        "restrictions": [{"kind": r.get("kind"), "subject": r.get("subject"), "scope": r.get("scope")}
                         for r in d.get("restrictions") or ()],
        "limits": d.get("limits") or {},
        "constraints": d.get("constraints") or {},
        "candidates": [name(k) for k in d.get("candidates") or ()][:10],
        "excluded": [{"name": name(e.get("id")), "reasons": e.get("reasons")} for e in d.get("excluded") or ()][:12],
        "calculations": d.get("calculations") or [],
        "notes_applied": [{"name": name(a.get("id")), "status": a.get("status"), "notes": a.get("notes")}
                          for a in d.get("applied") or ()],
        "conflicts": [{"name": name(c.get("id")), "status": c.get("status")} for c in d.get("conflicts") or ()],
        "limit_check": d.get("limit_check"), "unknown_dish": d.get("unknown_dish"),
    }


def turn_record(body, result, *, channel, consent, before, after, names, staff, path, total_ms, voice):
    """A whitelisted summary of one completed turn."""
    diag = result.get("diagnostics") or {}
    plan = diag.get("plan") or {}
    memory = diag.get("memory") or {}
    meaning = diag.get("meaning") or {}
    locale = diag.get("locale") or {}
    order = result.get("order")
    return {
        "channel": channel, "source": body.source, "transcript": body.text,
        "understood_as": result.get("understood_as"),
        "language": {"routed": result.get("language"), "reason": locale.get("reason"), "mode": locale.get("mode"),
                     "mixed": locale.get("mixed"), "acoustic_decode": locale.get("acoustic_decode")},
        "interpretation": {
            "intent": result.get("intent"), "stage": diag.get("stage"),
            "meaning_layer": meaning.get("layer"), "meaning_family": meaning.get("family"),
            "meaning_confidence": meaning.get("confidence"), "semantic_only_edit": meaning.get("semantic_only_edit"),
            "referenced_items": [{"item_id": r.get("item_id"), "name": names.get(r.get("item_id"), r.get("item_id")),
                                  "quantity": r.get("quantity")} for r in plan.get("references") or ()],
            "options": [{"item_id": k, "name": names.get(k, k)} for k in plan.get("options") or ()],
            "filters": {k: v for k, v in (plan.get("filters") or {}).items() if v is not None},
        },
        "context": {"focus": [{"item_id": k, "name": names.get(k, k)} for k in memory.get("focus") or ()],
                    "mentioned": [{"item_id": k, "name": names.get(k, k)} for k in memory.get("mentioned") or ()],
                    "preferences": memory.get("preferences") or diag.get("preferences") or {},
                    "pending_clarification": bool(memory.get("pending_clarification")),
                    "turn": memory.get("turn")},
        "proposed_operations": plan_steps(plan, names),
        "dietary": dietary_view(diag.get("dietary") or {}, names),
        "group": group_view(diag.get("group") or {}, names),
        "validation": {
            "problem": diag.get("problem"), "transaction_rejection": diag.get("transaction_rejection"),
            "failure_category": diag.get("failure_category"),
            "requires_clarification": bool(result.get("requires_clarification")),
            "read_back_instead_of_commit": bool(result.get("tentative")),
            "model_fallback": diag.get("fallback"), "advisory": diag.get("advisory"),
        },
        "cart_before": cart_view(before, names),
        "committed_changes": committed_changes(before, after, names),
        "cart_after": cart_view(after, names),
        "confirmation": {
            # A device gesture is passed in; otherwise the request itself says how consent arrived. A spoken
            # confirmation can only reach CONFIRM_ORDER with a receipt the server verified (main.respond refuses
            # consent-like speech without one).
            "consent": consent or (("spoken_with_server_receipt" if body.source == "local" and body.confirmation_receipt
                                    else "on_screen_button" if body.source == "text" else body.source)
                                   if result.get("intent") == "CONFIRM_ORDER" else None),
            "review_pending": bool(result.get("requires_confirmation")),
            "order_committed": bool(order) and result.get("intent") == "CONFIRM_ORDER",
            "order": {"number": order.get("number"), "status": order.get("status"),
                      "total_paise": order.get("total_paise")} if order else None,
            "dispatch_hold": result.get("dispatch"),
            "state": result.get("conversation_state"),
        } if result.get("intent") in {"CONFIRM_ORDER", "REQUEST_CONFIRMATION", "CANCEL_CONFIRMATION", "CANCEL_ORDER",
                                       "CHECK_ORDER_STATUS"} or order or result.get("requires_confirmation") else None,
        "staff_request": staff,
        "processing": path,
        "latency_ms": {"turn_total": total_ms, **(diag.get("timing_ms") or {})},
        "response": {"text": result.get("assistant_message"), "language": result.get("language"),
                     "speech_language": result.get("speech_language") or result.get("language"),
                     "localized": result.get("localized"), "configured_voice": voice},
    }


def refusal_record(body, exc, *, channel, total_ms, before, names):
    """A turn the server refused (consent not verified, duplicate request, ...): nothing was committed."""
    return {"channel": channel, "source": body.source, "transcript": body.text,
            "refused": {"status": getattr(exc, "status", None) or getattr(exc, "status_code", None),
                        "code": getattr(exc, "code", None) or type(exc).__name__,
                        "message": getattr(exc, "message", None) or str(getattr(exc, "detail", "") or "")[:200]},
            "cart_before": cart_view(before, names), "committed_changes": [],
            "latency_ms": {"turn_total": total_ms}}


def speech_record(result, *, language_mode, total_ms, refused=None):
    """One transcription request: provider, routed language, review flags, consent outcome. Never the audio."""
    result = result or {}
    diag = result.get("diagnostics") or {}
    consent = result.get("consent") or {}
    report = result.get("consent_report") or {}
    return {"provider": result.get("provider"), "language": result.get("language"), "language_mode": language_mode,
            "transcript": result.get("transcript"), "needs_review": result.get("needs_review"),
            "cloud_fallback": diag.get("cloud_fallback"), "second_opinion": diag.get("second_opinion"),
            "consent": {"decision": consent.get("decision"), "approved_via": consent.get("approved_via"),
                        "receipt_issued": bool(result.get("confirmation_receipt")),
                        "step": report.get("step"), "result": report.get("result"),
                        "rejection_reason": report.get("rejection_reason")} if consent or report else None,
            "refused": refused, "latency_ms": total_ms}


def voice_record(info, language, total_ms):
    return {"language": language, "provider": info.get("provider"), "model": info.get("model"),
            "voice": info.get("voice"), "cache": info.get("cache"), "fallback_reason": info.get("fallback_reason"),
            "latency_ms": total_ms}
