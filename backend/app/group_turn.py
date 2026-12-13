"""Group ordering in the conversation (docs/GROUP_ORDERING.md): reads a turn, keeps the group's requirements across
turns, presents one recommendation and executes it only when the customer explicitly accepts it.

Ordinary turns never enter this pathway: ``group.read`` needs a group size with something to plan, or an active group
recommendation with a follow-up. A turn that is neither drops any earlier recommendation, so it is never carried into
an unrelated ordinary order. A recommendation never changes the cart; acceptance re-validates availability, prices,
the budget against the cart as it is now and every restriction, then commits all lines atomically (dialogue.commit).
"""
from dataclasses import dataclass, field
from time import time

from . import dietary as D
from . import group as G
from . import memory as mem
from . import spoken as spoken_forms
from .language import message


@dataclass
class GroupPre:
    outcome: object = None
    kind: str = ""
    diagnostics: dict = field(default_factory=dict)


def _label(language):
    return lambda key, **data: message(language, key, **data)


def session_restrictions(context):
    """Restrictions this customer declared earlier in the session (dietary pathway), kept for the group plan: their own
    or a named companion's apply to one diner; a table-wide one applies to everyone."""
    individual, wide = [], []
    for r in (context.get("dietary") or {}).get("restrictions") or []:
        if r.get("kind") in ("preference", "limit"):
            continue
        if r.get("scope") == "table":
            wide.append({"kind": r["kind"], "subject": r["subject"]})
        else:
            individual.append({"kind": r["kind"], "subject": r["subject"], "count": 1})
    return individual, wide


def render_lines(plan_, items, language):
    from .dialogue import preparation
    parts = []
    for line in plan_["lines"]:
        item = items[line["item"]]
        instruction = line["instruction"]
        parts.append(spoken_forms.line(line["qty"], item, language, instruction,
                                       preparation(language, instruction) if instruction else ""))
    return spoken_forms.listing(parts, language)


def proposal_reply(state, plan_, items, language, money, cart_total, lead=None):
    label = _label(language)
    req = state["req"]
    ceiling = G.budget_total(req)
    budget = ""
    if cart_total:
        budget += label("g_with_cart", combined=money(cart_total + plan_["total"]))
    if ceiling:
        budget += label("g_within", budget=money(ceiling))
    parts = [lead] if lead else []
    parts.append(label("g_proposal", size=req["size"], lines=render_lines(plan_, items, language),
                       total=money(plan_["total"]), budget=budget))
    if req.get("kcal_person"):
        parts.append(label("g_kcal_person", limit=req["kcal_person"]))
    if req.get("kcal_total"):
        n = G.nutrition(plan_, items)
        parts.append(label("g_kcal_total", kcal=D.number(n["kcal"]), limit=req["kcal_total"]))
    if (req.get("kcal_person") or req.get("kcal_total")) and G.nutrition(plan_, items)["demo"]:
        parts.append(label("d_demo"))
    if not state.get("explained"):
        bread = any(l["role"] == "side" for l in plan_["lines"])
        parts.append(label("g_estimate_bread" if bread else "g_estimate"))
        if req.get("children"):
            parts.append(label("g_children"))
        state["explained"] = True
    unmarked = [l for l in plan_["lines"] if l["for"] == "restricted" and l["role"] == "main" and not any(
        t.startswith(("allergy:", "intolerance:")) for t in l["instruction"].split("|"))]
    if unmarked:
        needs = []
        for r in req.get("individual") or []:
            subject = message(language, f"subject_{r['subject']}") if r["kind"] in ("allergy", "intolerance") else ""
            needs.append(message(language, f"flag_{r['kind']}", subject=subject) if subject else
                         message(language, "with_no_dairy") if r["subject"] == "milk" else r["subject"].replace("_", " "))
        parts.append(label("g_individual", items=spoken_forms.listing(
            [spoken_forms.spoken_dish(items[l["item"]], language) for l in unmarked], language),
            needs=spoken_forms.listing(list(dict.fromkeys(needs)), language)))
    if any(t.startswith("allergy:") for l in plan_["lines"] for t in l["instruction"].split("|")):
        parts.append(label("g_allergy_kitchen"))
    parts.append(label("g_ask_add"))
    return " ".join(p for p in parts if p)


def _public(plan_, items):
    """A plan as the Inspector shows it: names, quantities, prices, notes and the checks each line was chosen under."""
    return {"total_paise": plan_["total"], "score": plan_.get("score"),
            "lines": [{"item_id": l["item"], "name": items.get(l["item"], {}).get("names", {}).get("en-IN", l["item"]),
                       "quantity": l["qty"], "unit_price_paise": l["price"], "line_total_paise": l["qty"] * l["price"],
                       "role": l["role"], "for": l["for"], "notes": l["instruction"],
                       "checks": [f"{r['kind']}:{r['subject']}" for r in l.get("checks") or []]}
                      for l in plan_["lines"]]}


def _store(plan_):
    """A plan kept in the session context (JSON): restriction dicts are small and kept for re-validation."""
    return {"lines": [dict(l) for l in plan_["lines"]], "total": plan_["total"], "score": plan_.get("score")}


def pre_turn(db, session, raw, language, items, current, context, memory, money, original=None, english=None,
             period=None):
    """None when this is not a group turn (and any earlier recommendation is dropped); else a GroupPre whose outcome
    answers the turn."""
    from .dialogue import Outcome
    from .ordering import cart
    state = context.get("group")
    if state and time() - state.get("at", 0) > mem.TTL_SECONDS:
        context.pop("group", None)
        state = None
    executed = bool(state and state.get("executed"))
    # A group request under discussion (with or without a recommendation on offer). After execution only a repeated
    # acceptance is read here ("add that" again is answered, never added twice).
    active = bool(state and state.get("req") and state["req"].get("size"))
    known = (state or {}).get("req", {}).get("size")
    reading = G.read(raw, items, active, known)
    source = "customer"
    if (active and state.get("plans") and not reading["relevant"] and original and original != raw
            and G.native_accept(original) and not G.read(original, items, True, known)["changes"]):
        reading = {**reading, "accept": True, "relevant": True, "option": None, "original": False}
        source = "customer_words"
    if active and not reading["relevant"] and original and G.native_cheaper(original):
        reading = {**reading, "cheaper": True, "relevant": True}
        source = "customer_words"
    if not reading["relevant"] and english and english != raw:
        # A cloud-language turn whose rendering was not verified (main.respond keeps such turns tentative): its
        # English rendering may plan or answer; any cart change in a tentative turn is rolled back and read back.
        alternative = G.read(english, items, active, known)
        if alternative["relevant"]:
            reading, source = alternative, "rendering"
    if executed and not reading["accept"]:
        # The earlier recommendation was added; anything else starts over (a new group request is read afresh).
        context.pop("group", None)
        state, executed, active = None, False, False
        reading, source = G.read(raw, items, False), "customer"
    if not reading["relevant"]:
        if state and original is not None and not english:
            # A cloud-language turn with no usable rendering was not understood at all: it is no evidence that the
            # customer moved on, so the recommendation under discussion is kept (it still expires with the context).
            return None
        if state:
            context.pop("group", None)  # Never carried into an unrelated ordinary order.
        return None
    label = _label(language)
    cart_total = current["total_paise"]
    resting = "CART_ACTIVE" if current["items"] else "BROWSING"
    diag = {"activated": True, "source": source, "reading": {k: v for k, v in reading.items() if k != "text"}}
    pre = GroupPre(diagnostics=diag)

    def done(kind, reply, state_name=None, intent="RECOMMEND_FOOD"):
        pre.kind = kind
        diag["kind"] = kind
        pre.outcome = Outcome(intent, reply, state_name or resting)
        if state is not None:
            state["at"] = time()
            diag["request"] = {k: v for k, v in state["req"].items() if v not in (None, [], False)}
            diag["budget_paise"] = G.budget_total(state["req"])
            diag["cart_total_paise"] = cart_total
        return pre

    # ------------------------------------------------------------------------------------------------- simple answers
    if executed:
        return done("already_added", label("g_already", total=money(cart_total)))
    offered = bool(state and state.get("plans"))
    if active and reading["decline"]:
        return done("declined", label("g_declined"))
    if offered and reading["price"]:
        return done("price", label("g_total_is", total=money(state["plans"][0]["total"])))
    if offered and reading["nutrition"]:
        n = G.nutrition(state["plans"][0], items)
        if len(n["missing"]) == len(state["plans"][0]["lines"]):
            reply = label("g_nutrition_none")
        else:
            reply = label("g_nutrition", kcal=D.number(n["kcal"]), protein=D.number(n["protein_g"]))
            if n["missing"]:
                reply += " " + label("g_nutrition_partial", items=", ".join(
                    spoken_forms.spoken_dish(items[k], language) for k in dict.fromkeys(n["missing"]) if k in items))
            if n["demo"]:
                reply += " " + label("d_demo")
        diag["nutrition"] = n
        return done("nutrition", reply)
    # ------------------------------------------------------------------------------------------------------ accept
    if reading["accept"]:
        if not offered:
            context.pop("group", None)
            return None
        chosen = state["plans"][0]
        if reading["original"] and state.get("history"):
            chosen = state["history"][0]
        elif reading["option"] is not None:
            if reading["option"] >= len(state["plans"]):
                return done("ask_option", label("g_no_option"))
            chosen = state["plans"][reading["option"]]
        return execute(db, session, chosen, state, items, current, context, memory, language, money, period,
                       done, diag)
    # ------------------------------------------------------------------------------------------- new request / change
    changes = reading["changes"]
    if not active:
        state = {"req": G.new_request(), "history": [], "plans": None}  # A new group request starts afresh.
    req = G.merge(state["req"], changes)
    individual, wide = session_restrictions(context)
    if individual or wide:
        req = G.merge(req, {"individual": [r for r in individual if not any(
            x["kind"] == r["kind"] and x["subject"] == r["subject"] for x in req["individual"])],
                            "group_wide": wide})
    if reading["replace"]:
        req["exclude"] = sorted(set(req.get("exclude") or []) | set(reading["replace"]))
    previous = state["plans"][0] if state.get("plans") else None
    if reading["cheaper"] and previous:
        req["cap_paise"] = previous["total"] - 1
    state["req"] = req
    context["group"] = state
    if not req.get("size"):
        context.pop("group", None)
        return None
    if req["size"] > G.MAX_DINERS:
        state["plans"] = None
        return done("too_many", label("g_too_many", limit=G.MAX_DINERS))
    plans, evidence = G.plan(req, items, period, cart_total, prefer_cheaper=bool(reading["cheaper"]))
    diag.update(evidence=evidence, plans=[_public(p, items) for p in plans])
    if plans:
        state["plans"] = [_store(p) for p in plans]
        if not state["history"]:
            state["history"] = [_store(plans[0])]
        lead = label("g_cheaper") if reading["cheaper"] and previous and plans[0]["total"] < previous["total"] else None
        return done("proposal", proposal_reply(state, plans[0], items, language, money, cart_total, lead))
    # Nothing feasible: explain the conflict briefly, keep the earlier recommendation on offer.
    ceiling = G.budget_total(req)
    if reading["cheaper"] and previous:
        req["cap_paise"] = None
        return done("cheapest", label("g_cheapest") + " " + label("g_ask_add"))
    if evidence.get("infeasible") == "over_budget" and ceiling:
        reply = label("g_over_budget", minimum=money(evidence["cheapest_paise"] + cart_total), budget=money(ceiling))
        if previous:
            reply += " " + label("g_keep_previous", total=money(previous["total"]))
        else:
            state["plans"] = None
            reply += " " + label("g_raise_budget")
        return done("over_budget", reply)
    why = evidence.get("infeasible") or ""
    who = next((w for w in ("restricted", "vegetarian") if w in why), "table")
    reply = label("g_none", why=label("g_why_no_dish", who=label(f"g_who_{who}")))
    if any(r["kind"] == "allergy" for r in req["individual"] + req["group_wide"]):
        reply += " " + label("g_none_allergy")
    if previous:
        reply += " " + label("g_keep_previous", total=money(previous["total"]))
    else:
        state["plans"] = None
    return done("infeasible", reply)


def execute(db, session, chosen, state, items, current, context, memory, language, money, period, done, diag):
    """Re-validate and commit the whole recommendation atomically, or change nothing and say why."""
    from .dialogue import commit as commit_plan
    from .ordering import cart
    label = _label(language)
    ceiling = G.budget_total(state["req"])
    problems, lines = G.revalidate(chosen, items, ceiling, current["total_paise"])
    diag["revalidation"] = problems
    if problems:
        names = ", ".join(dict.fromkeys(spoken_forms.spoken_dish(items[p["item"]], language)
                                        for p in problems if p.get("item") in items))
        kinds = {p["why"] for p in problems}
        if "unavailable" in kinds or "restriction" in kinds:
            lead = label("g_unavailable", items=names)
            state["req"]["exclude"] = sorted(set(state["req"].get("exclude") or []) | {
                p["item"] for p in problems if p["why"] in ("unavailable", "restriction")})
        elif "price_changed" in kinds:
            lead = label("g_price_changed", items=names)
        else:
            over = next(p for p in problems if p["why"] == "over_budget")
            lead = label("g_now_over", total=money(over["total"]), budget=money(over["ceiling"]))
        plans, evidence = G.plan(state["req"], items, period, current["total_paise"])
        diag.update(evidence=evidence, plans=[_public(p, items) for p in plans])
        if plans:
            state["plans"] = [_store(p) for p in plans]
            state["history"] = [_store(plans[0])]
            return done("replanned", proposal_reply(state, plans[0], items, language, money, current["total_paise"],
                                                    lead + " " + label("g_instead")))
        state["plans"] = None
        return done("not_added", lead)
    ops = [{"op": "add", "item": l["item"], "qty": l["qty"], "instruction": l["instruction"]} for l in lines]
    # The plan already applied every restriction it was built under (including this session's declared ones), so the
    # session-wide dietary hook does not re-apply the speaker's own restrictions to the friends' dishes.
    token = D.ACTIVE.set(None)
    try:
        outcome = commit_plan(db, session["id"], ops, items, current, memory, language, money, False, context)
    finally:
        D.ACTIVE.reset(token)
    committed = bool(outcome.ops)
    after = cart(db, session["id"])
    diag["committed"] = {"ops": ops if committed else [], "cart_total_paise": after["total_paise"],
                         "cart_version": after.get("version"), "atomic": True,
                         "allergy_flags": [{"item_id": op["item"], "notes": op["instruction"]} for op in ops
                                           if "allergy:" in op["instruction"]] if committed else []}
    if committed:
        state["plans"] = None
        state["executed"] = True
    pre = done("executed" if committed else "commit_refused", outcome.reply, outcome.state, outcome.intent)
    pre.outcome = outcome
    return pre
