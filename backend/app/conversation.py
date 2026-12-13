import json
import re
from time import perf_counter, time
from uuid import uuid4

from . import clock as clocks
from . import memory as mem
from . import spoken as spoken_forms
from . import recommend as engine
from .advice import advise, alternative
from .database import menu, popular_items
from .dialogue import Outcome, commit as commit_plan, handle as plan_turn, preparation as preparation_words, self_corrected
from .languages import NATIVE
from .substitution import same_but
from . import multilingual as lex
from .multilingual import cancel_order_words
from .transaction_meaning import explicit_removal, note_change, negated_change, recent_reversal, status_quo, unspecified_reduction
from .fallback import consult, eligible
from .language import detail_terms, message, speech_text
from .staff import request as request_staff
from .ordering import (OrderProblem, add, cart, customer_cancel, finalize, hold, holding, invalidate, order_view, stored_preparation,
                       review_cart, set_line, stop_hold)
from .seed import CATEGORIES, SPECIALTIES
from .schemas import ActionProposal, DishReference
from .understanding import (NEGATED_REMOVAL, clear_request, doubtful_request, MUTATIONS, QUANTITIES, RECOMMENDATIONS, VOCABULARY, budget, has, matches,  # noqa: F401
                            negated_mentions,
                            normalize, preparation_of, propose, qty)

def summary(lines, language):
    """Display "2 × Masala Dosa, 1 × Filter Coffee"; speech "two masala dosas and one filter coffee" (spoken.py)."""
    return spoken_forms.listing([spoken_forms.line(i["quantity"], {"id": i["item_id"], "names": i["names"]}, language,
                                       i["instruction"], message(language, i["instruction"]) if i["instruction"] else "")
                           for i in lines], language)


def money(paise):
    whole, fraction = divmod(paise, 100)
    text = str(whole)
    if len(text) > 3:
        prefix, suffix = text[:-3], text[-3:]
        groups = []
        while prefix:
            groups.insert(0, prefix[-2:])
            prefix = prefix[:-2]
        text = ",".join(groups + [suffix])
    return f"₹{text}" + (f".{fraction:02}" if fraction else "")


def apply_mutation(db, sid, intent, actions, items, instruction):
    before = cart(db, sid)["items"]
    for key, quantity in actions:
        item = items[key]
        lines = [i for i in before if i["item_id"] == key]
        if quantity is not None and not 1 <= quantity <= 20:
            raise OrderProblem("quantity")
        if intent == "ADD_ITEM":
            add(db, sid, item, quantity or 1, instruction)
            continue
        if not lines:
            raise OrderProblem("missing_line")
        if intent == "REMOVE_ITEM" and quantity is None:
            for line in lines:
                set_line(db, sid, key, 0, line["unit_price_paise"], line["instruction"])
            continue
        if intent in {"CHANGE_QUANTITY", "MODIFY_ITEM"} and not item["available"]:
            raise OrderProblem("unavailable")
        if intent == "MODIFY_ITEM":
            instruction = stored_preparation(item, instruction)
            target = [i for i in lines if i["instruction"] != instruction]
            if not target:
                continue
            plain = next((i for i in target if not i["instruction"]), None)
            if len(target) > 1 and not plain:
                raise OrderProblem("ambiguous_line")
            line = plain or target[0]
            count = quantity if quantity is not None else line["quantity"]
            if count > line["quantity"]:
                raise OrderProblem("quantity")
            set_line(db, sid, key, line["quantity"] - count, line["unit_price_paise"], line["instruction"])
            add(db, sid, item, count, instruction)
            continue
        if len(lines) != 1:
            raise OrderProblem("ambiguous_line")
        line = lines[0]
        if quantity is None:
            raise OrderProblem("quantity")
        count = line["quantity"] - quantity if intent == "REMOVE_ITEM" else quantity
        set_line(db, sid, key, count, line["unit_price_paise"], line["instruction"])



def clear_cart(db, session, current, context, memory, language):
    """Empty the unsubmitted cart atomically. The success reply is produced only after the deletion is read back:
    no lines, total zero, no pending review or held dispatch. Placed orders are never touched. Stale references
    into the old cart (the dish in focus, an open question or offer, a review challenge) go with it."""
    import sqlite3
    sid = session["id"]
    label = lambda key, **data: message(language, key, **data)
    if not current["items"]:
        db.execute("UPDATE carts SET pending_version=NULL, dispatch_at=NULL WHERE session_id=?", (sid,))
        return Outcome("CLEAR_CART", label("clear_not_orders" if session["last_order_id"] else "already_empty"),
                       "BROWSING")
    db.execute("SAVEPOINT clear_cart")
    try:
        db.execute("DELETE FROM cart_items WHERE session_id=?", (sid,))
        invalidate(db, sid, "BROWSING")
        after = cart(db, sid)
        if after["items"] or after["total_paise"] or after["requires_confirmation"] or "dispatch_in" in after:
            raise OrderProblem("clear_failed")
    except (OrderProblem, sqlite3.Error):
        db.execute("ROLLBACK TO SAVEPOINT clear_cart")
        db.execute("RELEASE SAVEPOINT clear_cart")
        return Outcome("UNKNOWN_INTENT", label("clear_failed"), "CART_ACTIVE")
    db.execute("RELEASE SAVEPOINT clear_cart")
    for key in ("last_item", "clarify", "offer", "review_challenge", "review_issued_at", "review_playback_until"):
        context.pop(key, None)
    memory["focus"] = []
    return Outcome("CLEAR_CART", label("cleared"), "BROWSING")


def remember(memory, context, before, after, language, intent, proposal, handled, advice, recommended, state,
             named=()):
    """Update structured conversation memory from what actually happened this turn."""
    mem.touch(memory, language)
    hint = (handled.references if handled else [ref.item_id for ref in proposal.references])
    changes = mem.record_diff(memory, before["items"], after["items"], hint)
    if advice:
        if advice.recommended:
            mem.recommend(memory, [i["id"] for i in advice.recommended])
            context["recommendations"] = [i["id"] for i in advice.recommended]
        mem.mention(memory, advice.focus)
    elif recommended and intent in RECOMMENDATIONS:
        mem.recommend(memory, [i["id"] for i in recommended])
    elif handled and not changes:
        mem.mention(memory, handled.references)
    elif intent in {"ASK_PRICE", "ASK_AVAILABILITY", "ASK_INGREDIENTS", "COMPARE_DISHES"}:
        mem.mention(memory, [ref.item_id for ref in proposal.references])
    elif named and not changes:
        mem.mention(memory, named)  # "Is the dal tadka spicy?" makes the dal what "it" means next.
    if intent == "CLEAR_CART" or (handled and handled.intent == "CLEAR_CART"):
        # Nothing from the emptied cart stays referable: "one more" / "that one" must not bring a dish back.
        memory["focus"], memory["mentioned"] = [], []
        context.pop("last_item", None)
    if memory["focus"]:
        context["last_item"] = memory["focus"][-1]
    if state == "AWAITING_CONFIRMATION":
        memory["last_review"] = {"version": after["version"], "total_paise": after["total_paise"],
                                 "turn": memory["turn"]}


def converse(*args, **kwargs):
    """One conversation turn (_converse), with the turn-scoped dietary state always cleared afterwards."""
    from . import dietary
    from .ordering import DROPPED_NOTES
    token = DROPPED_NOTES.set([])
    try:
        return _converse(*args, **kwargs)
    finally:
        dietary.end()
        DROPPED_NOTES.reset(token)


def _converse(db, session, raw, language, provider=None, *, context=None, locale_reason=None, diagnostics=False,
              fallback=None, hold_seconds=0, now=None, insight=None, rendered=False, model_first=False, phrased=False,
              original=None, interrupted=False):
    """One conversation turn. ``hold_seconds`` > 0 turns a confirmation into a pre-dispatch hold (spoken consent
    only; the caller decides): nothing reaches the kitchen until ordering.dispatch_due runs after the deadline.
    ``original``: the customer's own words when ``raw`` is a hosted rendering of them (cloud-assisted languages)."""
    started = perf_counter()
    spoken_forms.begin()
    sid = session["id"]
    held = interrupted or holding(db, sid)  # Read before anything below can change the cart.
    if context is None:
        context = json.loads(session["context"])
    pending = context.pop("clarify", None)
    if pending and pending.get("soft") and not answers_choice(normalize(raw), pending, context):
        pending = None  # A choice DineFlow offered is dropped once the customer moves on; it never blocks a review.
    state = session["state"]
    current = current_before = cart(db, sid)
    items = {i["id"]: i for i in menu(db, session["restaurant_id"])}
    # Restaurant-local time (never the container's UTC clock). A configured serving schedule is a hard constraint
    # for this turn; meal periods only shape suggestions (recommend.py).
    local = clocks.local_time(db, now, session["restaurant_id"])
    clocks.apply_schedule(items, local)
    in_cart = {i["item_id"] for i in current["items"]}
    label = lambda key, **data: message(language, key, **data)
    item_list = lambda keys: ", ".join(items[k]["names"][language] for k in keys if k in items)
    priced = lambda keys: ", ".join(f'{items[k]["names"][language]} ({money(items[k]["price_paise"])})' for k in keys)
    recommended = []
    order = None
    memory = mem.load(context, language)
    handled = advice = fallback_used = advisory_used = insight_proposal = None
    rejected = None  # Diagnostics only: the OrderProblem the transaction refused (and rolled back), if any.
    dietary = None
    parsed = {}
    reading_trace = {}  # use_insight: how a hosted reading was validated (Inspector).

    def stage_one(stage_pending=pending):
        # The grounded parser is pure (no writes), so its result can be shared between the planner's
        # fallback check and the normal path instead of parsing the same utterance twice.
        if stage_pending is not pending or "result" not in parsed:
            parsed["result"] = propose(raw, language, items, in_cart, context, stage_pending, provider)
        return parsed["result"][0]
    spoken = normalize(raw)
    staff_call = None
    preferences = context.setdefault("preferences", {})
    updates, request = engine.extract(spoken, items, has, VOCABULARY, budget, QUANTITIES)
    engine.merge(preferences, updates)
    suggestion = None
    offer = context.pop("offer", None)
    if offer and time() - offer.get("at", 0) > mem.TTL_SECONDS:
        offer = None  # Offers expire with the rest of the referential context: never a previous party's dish.
    offered = None
    # Dietary intelligence (docs/DIETARY_INTELLIGENCE.md): only when the words could need it, or when this session
    # established a restriction. An ordinary order never enters this pathway (no extra work, wording or calls).
    from . import diet_reading, diet_turn
    from . import dietary as diet_core
    diet_profile = context.get("dietary") or {}
    diet_state = diet_core.begin(diet_profile.get("restrictions"), diet_profile.get("acknowledged", ()))
    diet_pre = None
    diet_text = raw
    english = getattr(insight, "english", None)
    if (english and (not original or original == raw) and not diet_reading.relevant(raw) and not raw.isascii()
            and diet_reading.relevant(english)):
        # The model's English rendering was not verified (a dish word with a suffix, "మసాలా దోసలో"), so this turn may
        # answer but never act. A read-only dietary question is still answered from the rendering; a declaration,
        # retraction, limit, note or order in it is not taken from unverified words.
        unverified = diet_reading.read(english, items)
        if (unverified.question and not (unverified.declarations or unverified.retractions or unverified.reset
                                         or unverified.limits or unverified.notes or unverified.order)):
            diet_text = english
    elif (insight is not None and not (original or raw).isascii()
          and not diet_reading.relevant(raw) and not (english and diet_reading.relevant(english))
          and any(w in (original or raw) for words in lex.DIET_MARKERS["kcal"].values() for w in words)):
        # A cloud-language calorie question with no usable rendering (live 2026-12-13, Tamil "மொத்தம் எத்தனை
        # கலோரி?", total calories?, rendered as nothing): the customer's calorie word itself is read, for the
        # dishes they name, else the order.
        named = [items[k]["names"]["en-IN"] for k in lex.dishes_in(original or raw, items) if k in items]
        diet_text = f"How many calories in {' and '.join(named)}?" if named else "How many calories are in this?"
    # Intelligent group ordering (docs/GROUP_ORDERING.md): only a group request (diners with something to plan) or a
    # follow-up to a group recommendation under discussion; any other turn drops that recommendation.
    from . import group_turn
    group_pre = None
    if locale_reason != "explicit_request" and not pending and not current["requires_confirmation"] and not held:
        group_pre = group_turn.pre_turn(db, session, raw, language, items, current, context, memory, money, original,
                                        english, local.period)
        if group_pre is not None:
            handled = group_pre.outcome
            current = cart(db, sid)
            in_cart = {i["item_id"] for i in current["items"]}
    elif context.get("group") and locale_reason != "explicit_request":
        context.pop("group", None)
    if (group_pre is None and locale_reason != "explicit_request" and not pending
            # The verified English rendering of a cloud language (raw) and the customer's own words (original).
            and (diet_text is not raw or diet_reading.relevant(raw) or (original and diet_reading.relevant(original))
                 or diet_profile.get("ask_allergen")
                 or diet_profile.get("restrictions") or diet_profile.get("limits")
                 or (diet_profile.get("query") and diet_reading.read(raw, items).constraints))):
        diet_pre = diet_turn.pre_turn(db, session, diet_text, language, items, current, context, memory, money,
                                      original)
        if diet_pre is not None:
            diet_state["who"] = diet_pre.who
            if diet_pre.outcome is not None:
                handled = diet_pre.outcome
                current = cart(db, sid)
                in_cart = {i["item_id"] for i in current["items"]}
    clearing = clear_request(spoken, matches(spoken, items, False)[0]) if locale_reason != "explicit_request" else None
    if clearing == "ask" and (offer or not current["items"]):
        clearing = None  # "None of these" after a suggestion declines the suggestion, not the cart.
    if offer and offer.get("kind") == "clear" and offer.get("version") != current["version"]:
        offer = None  # The cart changed since "Shall I clear it?": that question no longer describes it.
    if offer and offer.get("kind") == "edit" and "version" in offer and offer["version"] != current["version"]:
        offer = None  # "Shall I add one more?" was about the cart as it was then; a newer change replaced it.
    if offer and not clearing and not pending and not current["requires_confirmation"] and locale_reason != "explicit_request":
        offered = answer_offer(spoken, offer, items)
    if handled is not None:
        pass  # Answered by the dietary pathway above.
    elif clearing == "clear" or (offered and offered != "decline" and offer.get("kind") == "clear"):
        handled = clear_cart(db, session, current, context, memory, language)
    elif clearing == "negated":
        handled = Outcome("UNKNOWN_INTENT", label("clear_kept", summary=label(
            "cart", items=summary(current["items"], language), total=money(current["total_paise"]))
            if current["items"] else label("empty")), "CART_ACTIVE" if current["items"] else "BROWSING")
    elif clearing == "ask":
        handled = offer_clear(current, context, language)
    elif (locale_reason != "explicit_request" and NEGATED_REMOVAL.search(spoken) and not has(spoken, "add")
          and (kept := [key for key in dict.fromkeys(k for *_, k in matches(spoken, items, False)[0]) if key in in_cart])):
        # "Don't remove the masala dosa": the customer wants it kept. Never answered with "shall I take it off?".
        handled = Outcome("UNKNOWN_INTENT", label("kept_named", item=engine.names_joined(
            [engine.spoken_name(items[k], language) for k in kept], language)), "CART_ACTIVE")
    elif locale_reason != "explicit_request" and (kept := negated_change(original or raw, items, current["items"])):
        # "कॉफ़ी कम मत करो" (don't reduce the coffee), "ಕಾಫಿ ಕಡಿಮೆ ಮಾಡಬೇಡಿ": the customer wants the current quantity
        # kept. Decided on their own words before any reading; never answered with "add or remove?" or an offer.
        handled = Outcome("UNKNOWN_INTENT", label("kept_named", item=engine.names_joined(
            [engine.spoken_name(items[k], language) for k in kept], language)), "CART_ACTIVE")
    elif (locale_reason != "explicit_request" and not current["requires_confirmation"] and not pending
          and (plain := note_change(original or raw, items, current["items"]))):
        handled = commit_plan(db, sid, plain, items, current, memory, language, money, False, context)
    elif (locale_reason != "explicit_request" and not current["requires_confirmation"] and not pending
          and (gone := explicit_removal(original or raw, items, current["items"]))):
        # "गुलाब जामुन निकाल देना, वो नहीं चाहिए अभी": the dish and the action are clear, so the reversible edit is made
        # at once (docs/REAL_WORLD_VOICE.md). Final dispatch keeps every safeguard; this is ordinary cart editing.
        handled = commit_plan(db, sid, [{"op": "remove", "item": key, "qty": None, "instruction": None} for key in gone],
                              items, current, memory, language, money, False, context)
    elif (locale_reason != "explicit_request" and not current["requires_confirmation"] and not pending
          and (reversal := recent_reversal(original or raw, items, current["items"],
                                           [e for e in memory["events"] if e["turn"] == memory["turn"]]))):
        # "Wait, keep it" right after "remove the butter naan": the previous turn's committed change is inspected.
        # Only servings taken off + "keep" -> put back exactly those servings (a normal validated cart commit; a
        # placed order is never touched: events record only this cart). "Leave it" after a change could mean either
        # -> a specific question whose "yes" puts it back. Only added + "keep" / "leave it" -> nothing changes.
        kind, ops = reversal
        listed = spoken_forms.listing([spoken_forms.line(op.get("qty") or 1, items[op["item"]], language)
                                       for op in ops if "op" in op], language)
        if kind == "restore":
            handled = commit_plan(db, sid, ops, items, current, memory, language, money, False, context)
        elif kind == "kept":
            handled = Outcome("UNKNOWN_INTENT", label("kept_named", item=engine.names_joined(
                [engine.spoken_name(items[op["item"]], language) for op in ops], language)), "CART_ACTIVE")
        else:
            context["offer"] = {"ops": ops, "kind": "edit", "at": time(), "version": current["version"]}
            handled = Outcome("UNKNOWN_INTENT", label("restore_offer", items=listed),
                              "CART_ACTIVE" if current["items"] else "BROWSING")
    elif (locale_reason != "explicit_request" and not current["requires_confirmation"] and not pending
          and (fewer := unspecified_reduction(original or raw, items, current["items"]))):
        # "Fewer idlis" / "इडली कम कर दो": a reduction with no number. Ask how many; never invent a quantity. A bare
        # number next turn answers it (understanding.propose: pending needs_quantity).
        have = sum(l["quantity"] for l in current["items"] if l["item_id"] == fewer)
        context["clarify"] = {"ids": [fewer], "intent": "REMOVE_ITEM", "instruction": "",
                              "references": [DishReference(item_id=fewer).model_dump()], "quantity": None,
                              "needs_quantity": True}
        handled = Outcome("REMOVE_ITEM", label("how_many_fewer", item=engine.spoken_name(items[fewer], language),
                                               count=spoken_forms.number(have, language)), "CLARIFICATION_REQUIRED")
    elif (locale_reason != "explicit_request" and not current["requires_confirmation"]
          and not any(e["turn"] == memory["turn"] for e in memory["events"])
          and (kept := status_quo(original or raw, items, current["items"])) is not None):
        # "Leave it as it is" / "never mind" / "don't change anything" / "रहने दो" / "ಹಾಗೇ ಇರಲಿ" / "అలాగే ఉంచండి", and
        # nothing else: decided on the customer's own words before any reading, so a reading that turned it into a
        # removal (or an add-or-remove question) never runs. Any open question or offer is dropped with it. After a
        # change in the previous turn the words may mean "undo that": left to the planner (undo / retain).
        state_now = "CART_ACTIVE" if current["items"] else "BROWSING"
        if kept:
            reply = label("kept_named", item=engine.names_joined([engine.spoken_name(items[k], language) for k in kept],
                                                                 language))
        elif current["items"]:
            reply = label("no_net_change", total=money(current["total_paise"]))
        else:
            reply = label("kept", summary=label("empty"))
        handled = Outcome("VIEW_CART", reply, state_now, kept)
    elif offered == "decline":
        handled = Outcome("UNKNOWN_INTENT", label("offer_declined"), "CART_ACTIVE" if in_cart else "BROWSING")
    elif isinstance(offered, tuple):
        # "Two of that" after "idli or plain dosa?": keep the quantity, ask only which one.
        _, count, ids = offered
        context["clarify"] = {"ids": ids, "intent": "ADD_ITEM", "instruction": "", "references": [],
                              "quantity": count, "needs_quantity": False, "soft": True}
        names = [engine.spoken_name(items[k], language) for k in ids]
        handled = Outcome("ADD_ITEM", label("which_of_two", first=names[0], second=names[1]), "CLARIFICATION_REQUIRED")
    elif offered:
        handled = commit_plan(db, sid, offered, items, current, memory, language, money, False, context)
    if locale_reason != "explicit_request" and has(spoken, "call_staff") and not has(spoken, "negated_add") \
            and not re.search(r"\b(don ?t|do not|no need)\b", spoken):
        reason = "confirmation" if current["requires_confirmation"] else "assistance"
        staff_call = (reason, *request_staff(db, session, language, reason, detail=raw))
    elif (not handled and locale_reason != "explicit_request" and not current["requires_confirmation"]
          and diet_pre is None and (has(spoken, "allergy") or has(spoken, "dietary_safety"))
          and not diet_reading.relevant(raw) and not (original and diet_reading.relevant(original))):
        # Allergy, Jain, vegan, gluten, nut, halal or calorie questions: DineFlow states only what the restaurant
        # recorded (ingredients and allergens of the dishes named) and refers suitability to staff. No planner, model,
        # offer or recommendation answers them, and nothing is added to the cart: suitability is never guessed.
        named = list(dict.fromkeys(key for *_, key in matches(spoken, items, False)[0]))[:3]
        dietary = ((ActionProposal(intent="ASK_INGREDIENTS", language=language,
                                   references=tuple(DishReference(item_id=k) for k in named)), None) if named
                   else (ActionProposal(intent="ASK_INGREDIENTS", language=language), "allergy"))
    elif handled:
        pass  # The customer answered "Would you like that?" / "Shall I add ...?".
    elif (model_first and insight is not None and not pending and not current["requires_confirmation"]
          and locale_reason != "explicit_request"
          and (led := use_insight(db, sid, raw, insight, items, current, context, memory, language, money,
                                  preferences, request, model_first=True, phrased=phrased,
                                  offers=[op["item"] for op in (offer or {}).get("ops", [])], original=original,
                                  trace=reading_trace))
          and any(led)):
        # Enhanced profile: the model interpreted the turn; DineFlow verified it (corroborated / read back / grounded).
        handled, insight_proposal = led
        advisory_used = {"intent": insight.intent, "outcome": handled.intent if handled else insight_proposal.intent,
                         "reasons": insight.reasons, "latency_ms": insight.latency_ms, "model_first": True,
                         "validation": dict(reading_trace)}
    elif (locale_reason != "explicit_request" and not pending and not current["requires_confirmation"]
          and (alternatives := same_but(raw, items, current["items"], memory))):
        key, count, wanted, change, more = alternatives
        context["offer"] = {"ops": [], "groups": [change, more], "kind": "alternatives", "at": time()}
        prep = preparation_words(language, wanted)
        handled = Outcome("MODIFY_ITEM", label("same_but_ask", items=spoken_forms.counted(count, items[key], language),
                                               preparation=prep, count=spoken_forms.number(count, language)),
                          "CART_ACTIVE")
    elif locale_reason != "explicit_request":
        if not pending:
            advice = advise(raw, language, items, context.setdefault("preferences", {}), in_cart, memory, money)
        if advice is not None and advice.reply is None:
            advice = None  # A preference-shaped request ("something light"): the contextual engine answers it.
            request["engine"] = True
        budget_only = "maximum_price_paise" in updates and not matches(spoken, items, False)[0]
        if advice is None and not request.get("engine") and not budget_only and not (
                current["requires_confirmation"] and has(normalize(raw), "hold_confirmation")):
            # (budget_only: "make that under 80" states a price limit about no dish -- not a cart edit to plan.)
            handled = plan_turn(db, sid, raw, language, items, current, context, memory, money, pending,
                                legacy_intent=lambda: (stage_one().intent, parsed["result"][1]))
    if staff_call:
        proposal, problem = ActionProposal(intent="CALL_STAFF", language=language), None
    elif dietary is not None:
        proposal, problem = dietary
    elif insight_proposal is not None and not handled:
        proposal, problem = insight_proposal, None
    elif request.get("engine") and not handled:
        proposal, problem = ActionProposal(intent="RECOMMEND_FOOD", language=language), None
        if pending:
            context["clarify"] = pending  # Asking for a person never drops an open question.
    elif handled or advice:
        proposal, problem = ActionProposal(intent=(handled or advice).intent, language=language,
                                           resolves_pending=True), None
        if (handled and pending and "clarify" not in context and pending.get("plan") is None
                and handled.intent != "CLEAR_CART"):
            context["clarify"] = pending  # A contextual edit never silently drops an unrelated question.
    else:
        if pending and pending.get("plan") is not None:
            pending = None  # The customer moved on instead of answering; never run a stale plan later.
            parsed.clear()
        stage_one(pending)
        proposal, problem = parsed["result"]
        from .dialogue import EVERYTHING, EXCEPT, UNDO
        if (proposal.intent in MUTATIONS and not pending and not problem and locale_reason != "explicit_request"
                and (UNDO.search(spoken) or (EXCEPT.search(spoken) and EVERYTHING.search(spoken)))):
            # The planner could not follow an "undo" or an "everything except": the simple parser cannot see either and
            # would execute the words as if they were not there ("remove everything except the coffee" removed the
            # coffee). (A correction it cannot follow is answered by the planner itself: dialogue.handle.)
            handled = Outcome("UNKNOWN_INTENT", label("correction_unclear"), "CART_ACTIVE" if in_cart else "BROWSING")
            proposal, problem = ActionProposal(intent="UNKNOWN_INTENT", language=language, resolves_pending=True), None
        elif proposal.intent in MUTATIONS and not pending and not problem and locale_reason != "explicit_request":
            from .transaction_meaning import conflicts
            ops = [{"op": {"ADD_ITEM": "add", "REMOVE_ITEM": "remove"}.get(proposal.intent, "modify"), "item": ref.item_id,
                    "qty": ref.quantity} for ref in proposal.references if ref.item_id in items]
            against = conflicts(ops, current["items"], items, raw)
            if against:
                # "Take one masala dosa out" read as an order: the words take the dish off. Never added on a guess.
                handled = Outcome("UNKNOWN_INTENT", label("direction_unclear", item=engine.names_joined(
                    [engine.spoken_name(items[k], language) for k in against], language)),
                    "CART_ACTIVE" if in_cart else "BROWSING")
                proposal, problem = ActionProposal(intent="UNKNOWN_INTENT", language=language,
                                                   resolves_pending=True), None
        if (proposal.intent == "UNKNOWN_INTENT" and not pending and not problem
                and (set(updates) & {"portion", "avoid_spicy", "likes_spicy", "vegetarian", "maximum_price_paise"}
                     or request.get("split_spice")) and not matches(spoken, items, False)[0]):
            # "Nothing too heavy, please": a stated preference with nothing else in it asks for a suggestion.
            proposal = ActionProposal(intent="RECOMMEND_FOOD", language=language)
        elif (problem == "quantity" and not pending and "maximum_price_paise" in updates
              and not matches(spoken, items, False)[0]):
            # "Hmm, make that under 80": no dish, a stated price limit and a number too large to be a quantity --
            # the customer changed their budget. Suggest within it, as for any stated price limit; no cart change.
            proposal, problem = ActionProposal(intent="FILTER_BUDGET", language=language), None
        if (insight is not None and proposal.intent == "UNKNOWN_INTENT" and not pending and not problem
                and not handled and not reading_trace.get("decision") and locale_reason != "explicit_request"):
            # (Not after model-first validation deferred to this pipeline: the reading it set aside -- a negation or
            # correction it ignored -- would come back here as a read-back offer.)
            # Optional hosted advice (intelligence.py): validated, and never a cart change on the model's word.
            handled, mapped = use_insight(db, sid, raw, insight, items, current, context, memory, language, money,
                                          preferences, request)
            advisory_used = {"intent": insight.intent, "outcome": handled.intent if handled else mapped.intent if mapped else None,
                             "reasons": insight.reasons, "latency_ms": insight.latency_ms}
            if handled:
                proposal, problem = ActionProposal(intent=handled.intent, language=language, resolves_pending=True), None
            elif mapped:
                proposal = mapped
        if (fallback is not None and proposal.intent == "UNKNOWN_INTENT" and not pending and not handled
                and locale_reason != "explicit_request" and eligible(normalize(raw))):
            # Optional Stage 3, only for requests every deterministic stage failed to understand.
            ops, stage3_ms = consult(fallback, raw, language, items, current["items"], memory)
            fallback_used = {"latency_ms": stage3_ms, "accepted": bool(ops)}
            if ops:
                handled = commit_plan(db, sid, ops, items, current, memory, language, money, False, context)
                proposal, problem = ActionProposal(intent=handled.intent, language=language,
                                                   resolves_pending=True), None
    if proposal.intent == "CALL_STAFF" and not staff_call:
        # The meaning layer recognised a request for a person ("waiter calling possible?").
        reason = "confirmation" if current["requires_confirmation"] else "assistance"
        staff_call = (reason, *request_staff(db, session, language, reason, detail=raw))
    if (insight is not None and advisory_used is None and not handled and proposal.intent in {"RECOMMEND_FOOD", "FILTER_BUDGET",
                                                                     "FILTER_VEGETARIAN", "FILTER_NON_VEGETARIAN"}
            and insight.intent in {"RECOMMEND", "PAIRING"}):
        # Several preferences said together: the hosted reading fills only what the local reading missed.
        apply_preferences(insight.preferences, preferences, request, only_missing=True)
        advisory_used = {"intent": insight.intent, "outcome": "preferences", "reasons": insight.reasons,
                         "latency_ms": insight.latency_ms}
    understood = perf_counter()
    intent, instruction = proposal.intent, proposal.instruction
    if (intent == "REQUEST_CONFIRMATION" and not current["requires_confirmation"] and not handled
            and NOT_PLACING.search(spoken)):
        # "Don't place the order yet, I'm still deciding": no review is opened (a review asks "shall I place it?").
        handled = Outcome("UNKNOWN_INTENT", label("not_placed_yet"), "CART_ACTIVE" if in_cart else "BROWSING")
        intent, proposal = "UNKNOWN_INTENT", ActionProposal(intent="UNKNOWN_INTENT", language=language,
                                                            resolves_pending=True)
    if rendered and original and cancel_order_words(original) and intent in {"CANCEL_ORDER", "UNKNOWN_INTENT",
                                                                               "CANCEL_CONFIRMATION"}:
        # "ഓർഡർ റദ്ദാക്കൂ": the customer's own words say cancel + order (not negated), whatever the rendering
        # made of them. Cancelling keeps customer_cancel's limits; with nothing placed it withdraws the review.
        intent, handled = "CANCEL_ORDER", None
    elif rendered and intent in {"CONFIRM_ORDER", "CANCEL_ORDER"}:
        # ``raw`` is a hosted model's English rendering of the customer's words: it may build a cart, never place or
        # cancel an order. That stays a deliberate action on the screen or device.
        handled = Outcome("UNKNOWN_INTENT", label("use_screen_for_order"),
                          "AWAITING_CONFIRMATION" if current["requires_confirmation"] else
                          "CART_ACTIVE" if in_cart else "BROWSING")
        intent = "UNKNOWN_INTENT"
    if (intent == "CONFIRM_ORDER" and not pending and not held and not current["requires_confirmation"]
            and current["items"]):
        # "Yes, confirm" before the order was read back: read the complete cart and total first. Consent is only
        # ever given to a reviewed cart version.
        intent = "REQUEST_CONFIRMATION"
    if current["requires_confirmation"] and intent != "CONFIRM_ORDER" and has(normalize(raw), "hold_confirmation"):
        intent, problem = "CANCEL_CONFIRMATION", None
    elif interrupted and intent in {"REQUEST_CONFIRMATION", "CONFIRM_ORDER"} and has(normalize(raw), "hold_confirmation"):
        # "ನಿಲ್ಲಿಸಿ" spoken over a held order: the hold is already stopped; a semantic reading as "place the order"
        # must not open a fresh review (found in f479c6a with the semantic layer on, fixed 2026-12-13).
        intent, problem = "CANCEL_CONFIRMATION", None
    dispatched = context.get("dispatched") or {}
    if (not held and not current["requires_confirmation"] and dispatched.get("order_id") == session["last_order_id"]
            and dispatched.get("at", 0) > time() - 30 and has(normalize(raw), "hold_confirmation")):
        # "Stop!" just after a held order went out: cancel that order (customer_cancel's rules), never a review.
        intent, problem = "CANCEL_ORDER", None
    actions = [(ref.item_id, ref.quantity) for ref in proposal.references]
    if (intent == "ASK_PRICE" and actions and current["items"] and not matches(spoken, items, False)[0]
            and all(key in in_cart for key, _ in actions)):
        # "How much is that?" right after ordering names no dish: "that" is the order, not the last dish added.
        intent, actions = "GET_TOTAL", []
    if (intent == "MODIFY_ITEM" and actions and instruction and not proposal.requires_clarification
            and all(key in items and key not in in_cart for key, _ in actions)
            and not re.search(r"\b(make|prepare|keep|change|turn|switch|बनाओ|बना दो|बनाइए)\b", spoken)):
        # "One masala dosa extra spicy" with no masala dosa yet orders it that way; only "make the dosa ..." modifies.
        intent = "ADD_ITEM"
    if (intent in MUTATIONS and not handled and not advice
            and doubtful_request(raw, items) == "unclear_replacement"):
        # "X की जगह Y" where neither dish was clearly named: never turn a garbled swap into another change.
        handled = Outcome("UNKNOWN_INTENT", label("replace_unclear"), "CART_ACTIVE" if in_cart else "BROWSING")
        intent, actions, problem = "UNKNOWN_INTENT", [], None
    if (intent == "ADD_ITEM" and actions and not handled and not advice and not current["requires_confirmation"]
            and all(key in in_cart for key, _ in actions) and set(spoken.split()) & MAKE_VERBS
            and not has(spoken, "another") and not re.search(r"\b(one more|more|also|aur ek|और एक|ಇನ್ನೊಂದು)\b", spoken)):
        # "Make the paneer tikka <something we did not catch>": a dish already ordered plus "make" is about how it is
        # prepared. Never add a second one on a guess; ask.
        if instruction:
            intent = "MODIFY_ITEM"  # "Make the paneer tikka less spicy" with it already ordered: change that one.
        else:
            names = engine.names_joined([engine.spoken_name(items[k], language) for k, _ in actions], language)
            handled = Outcome("UNKNOWN_INTENT", label("change_or_add", item=names), "CART_ACTIVE")
            intent, actions, problem = "UNKNOWN_INTENT", [], None
    if intent == "ADD_ITEM" and actions and not handled and not advice:
        refused = negated_mentions(spoken, items)
        if refused and all(key in refused for key, _ in actions):
            # "No coffee please": never an addition, whichever layer proposed it (lexical, semantic or hosted).
            handled = Outcome("UNKNOWN_INTENT", negated_reply([k for k, _ in actions], items, current, context,
                                                              language), "CART_ACTIVE" if in_cart else "BROWSING")
            intent, actions, problem = "UNKNOWN_INTENT", [], None
        elif refused:
            actions = [(key, count) for key, count in actions if key not in refused]
            proposal.steps = []

    if state == "CLARIFICATION_REQUIRED":
        state = "AWAITING_CONFIRMATION" if current["requires_confirmation"] else ("CART_ACTIVE" if in_cart else "BROWSING")

    # Any turn during a pre-dispatch hold other than repeating the consent stops the dispatch first. A plain
    # stop / wait / cancel is only that; anything else ("stop, add a coffee") is then handled as usual.
    hold_reply, prefix = None, ""
    if held and not interrupted and intent == "CONFIRM_ORDER" and not pending and holding(db, sid):
        state = "DISPATCH_PENDING"
        hold_reply = label("dispatch_pending", seconds=max(1, round(cart(db, sid).get("dispatch_in", 0))))
    elif held:
        stop_hold(db, sid)
        current = cart(db, sid)
        state = "CART_ACTIVE" if current["items"] else "BROWSING"
        if intent in {"CANCEL_CONFIRMATION", "CANCEL_ORDER"} or (not handled and not advice and not staff_call
                                                                and intent in {"UNKNOWN_INTENT", "CONFIRM_ORDER"}):
            hold_reply = label("dispatch_stopped")
        else:
            prefix = label("dispatch_stopped") + " "

    def clarification(ids, needs_quantity=False):
        if needs_quantity:
            return label("clarify_quantity")
        return label("clarify", items=item_list(ids)) if ids else label("unknown_item")

    def cancel_stale_review():
        if current["requires_confirmation"]:
            db.execute("UPDATE carts SET pending_version=NULL, dispatch_at=NULL WHERE session_id=?", (sid,))

    if hold_reply is not None:
        reply = hold_reply
    elif staff_call:
        reason, _, created = staff_call
        key = "staff_already" if not created else ("staff_called_confirm" if reason == "confirmation" else "staff_called")
        reply = label(key, table=session["table_number"])
    elif handled:
        reply, state = handled.reply, handled.state
        if diet_pre is not None and diet_pre.outcome is handled:
            recommended = [items[k] for k in diet_pre.diagnostics.get("recommended", []) if k in items]
    elif advice:
        reply = advice.reply
        recommended = advice.recommended
        if state in {"IDLE", "BROWSING"}:
            state = "BROWSING"
    elif locale_reason == "explicit_request":
        reply = label("language_switched")
        if pending:
            context["clarify"] = pending
            state = "CLARIFICATION_REQUIRED"
    elif problem:
        reply = label(problem)
        if intent in MUTATIONS:
            cancel_stale_review()
            state = "CART_ACTIVE" if in_cart else "BROWSING"
        if pending:
            context["clarify"] = pending
            state = "CLARIFICATION_REQUIRED"
    elif pending and proposal.requires_clarification:
        context["clarify"] = pending
        state, reply = "CLARIFICATION_REQUIRED", clarification(pending["ids"], pending.get("needs_quantity"))
    elif proposal.requires_clarification and not proposal.options and intent in MUTATIONS - {"ADD_ITEM"} \
            and not proposal.references and not proposal.needs_quantity:
        # "Make the dosa less spicy" with no dosa in the order: say so, and leave no empty question behind.
        reply = label("missing_line" if current["items"] else "empty")
    elif proposal.requires_clarification:
        ids = proposal.options
        context["clarify"] = {"ids": list(ids), "intent": intent, "instruction": instruction,
                              "references": [ref.model_dump() for ref in proposal.references],
                              "quantity": proposal.unresolved_quantity, "needs_quantity": proposal.needs_quantity}
        if intent in MUTATIONS:
            cancel_stale_review()
        state = "CLARIFICATION_REQUIRED"
        reply = clarification(ids, proposal.needs_quantity)
        if actions and intent == "ADD_ITEM":
            staged = spoken_forms.listing([spoken_forms.line(count or 1, items[key], language) for key, count in actions], language)
            reply = label("staged", items=staged, question=reply)
    elif proposal.semantic_only and intent == "ADD_ITEM" and has(spoken, "negation"):
        # "Don't bring any vada": a negated sentence is never an addition, whatever the model thinks.
        reply = negated_reply([key for key, _ in actions], items, current, context, language)
    elif (proposal.semantic_only and intent in MUTATIONS and actions and not current["requires_confirmation"]
          and not confident_edit(provider, intent)):
        # Only the meaning layer supports this edit ("two coffee put"): read the interpretation back as a question.
        # A wrong guess costs a "no", never a wrong cart. The lexical rules did not see an order here.
        ops = offer_ops(intent, actions, instruction, items, current["items"])
        if ops:
            context["offer"] = {"ops": ops, "kind": "edit", "at": time()}
            reply = offer_text(ops, items, language)
        else:
            reply = label("repeat_specific")
    elif proposal.steps and intent in MUTATIONS:
        db.execute("SAVEPOINT compound_mutation")
        try:
            for step in proposal.steps:
                apply_mutation(db, sid, step.operation, [(ref.item_id, ref.quantity) for ref in step.references],
                               items, step.instruction)
        except OrderProblem as exc:
            rejected = str(exc)
            db.execute("ROLLBACK TO compound_mutation")
            cancel_stale_review()
            state, reply = ("CART_ACTIVE" if in_cart else "BROWSING"), label(str(exc))
            absent = next((r.item_id for step in proposal.steps if step.operation != "ADD_ITEM"
                           for r in step.references if r.item_id not in in_cart), None)
            if rejected == "missing_line" and absent in items:
                reply = label("missing_named", item=items[absent]["names"][language])
        else:
            invalidate(db, sid)
            current = cart(db, sid)
            state = "CART_ACTIVE" if current["items"] else "BROWSING"
            reply = label("cart", items=summary(current["items"], language), total=money(current["total_paise"])) if current["items"] else label("empty")
            context["last_item"] = proposal.steps[-1].references[-1].item_id
        finally:
            db.execute("RELEASE compound_mutation")
    elif intent in MUTATIONS or intent in {"ASK_PRICE", "ASK_AVAILABILITY", "ASK_INGREDIENTS", "COMPARE_DISHES"}:
        if not actions:
            reply = label("unknown_item")
        elif intent in MUTATIONS:
            db.execute("SAVEPOINT mutation")
            try:
                consolidated = {}
                for key, count in actions:
                    if key in consolidated and intent == "ADD_ITEM":
                        count = (consolidated[key] or 1) + (count or 1) if count != 0 else 0
                    consolidated[key] = count
                apply_mutation(db, sid, intent, list(consolidated.items()), items, instruction)
            except OrderProblem as exc:
                rejected = str(exc)
                db.execute("ROLLBACK TO mutation")
                cancel_stale_review()
                state = "CART_ACTIVE" if in_cart else "BROWSING"
                reply = label(str(exc))
                absent = next((key for key in consolidated if key not in in_cart), None)
                if str(exc) == "missing_line" and intent != "ADD_ITEM" and absent in items:
                    reply = label("missing_named", item=items[absent]["names"][language])
                if str(exc) == "unavailable" and intent == "ADD_ITEM":
                    failed = next((items[key] for key, _ in consolidated.items() if not items[key]["available"]), None)
                    if failed and failed.get("off_schedule"):
                        reply = label("not_served_now", item=engine.spoken_name(failed, language))
                    suggestion = alternative(failed, items) if failed else None
                    if suggestion and not failed.get("off_schedule"):
                        reply = label("unavailable_alternative", alternative=suggestion["names"][language])
                    elif suggestion:
                        reply += " " + label("offer_named", item=engine.spoken_name(suggestion, language))
                if pending:
                    context["clarify"] = pending
                    state = "CLARIFICATION_REQUIRED"
            else:
                invalidate(db, sid)
                current = cart(db, sid)
                state = "CART_ACTIVE" if current["items"] else "BROWSING"
                total = money(current["total_paise"])
                reply = label("updated", total=total)
                if intent == "ADD_ITEM":
                    noted = {key: stored_preparation(items[key], instruction) for key in consolidated}
                    added = spoken_forms.listing([spoken_forms.line(count or 1, items[key], language, noted[key],
                                                        message(language, noted[key]) if noted[key] else "")
                                            for key, count in consolidated.items()], language)
                    reply = label("items_added", items=added, total=total)
                elif len(consolidated) == 1:
                    # A single touched item lets the reply name the exact result (read back
                    # from the committed cart, never from the request) instead of a generic
                    # "updated" -- this is the common case customers actually hit.
                    key = next(iter(consolidated))
                    name = items[key]["names"][language]
                    line = next((i for i in current["items"] if i["item_id"] == key), None)
                    if intent == "REMOVE_ITEM" and not line:
                        reply = label("item_removed", item=name, total=total)
                    elif intent in {"CHANGE_QUANTITY", "REMOVE_ITEM"} and line:
                        reply = label("quantity_updated", item=name, quantity=line["quantity"], total=total)
                    elif intent == "MODIFY_ITEM" and line:
                        reply = label("item_modified", item=name, total=total)
                else:
                    # Several dishes changed: name each change and its committed result ("the quantity of Idli is
                    # now 2 and ..."), read from the cart before and after, never the generic "updated".
                    from .dialogue import describe_changes, join as join_parts
                    kind = {"CHANGE_QUANTITY": "set", "REMOVE_ITEM": "remove", "MODIFY_ITEM": "modify"}.get(intent, "add")
                    fragments = describe_changes(current_before["items"], current["items"],
                                                 [{"op": kind, "item": key} for key in consolidated], items, language,
                                                 money)
                    if fragments:
                        reply = label("done_changes", changes=join_parts(fragments, language), total=total)
                context["last_item"] = actions[-1][0]
            finally:
                db.execute("RELEASE mutation")
        else:
            keys = list(dict.fromkeys(k for k, _ in actions))
            context["last_item"] = keys[-1]
            if intent == "ASK_INGREDIENTS":
                reply = " ".join(label("ingredients", item=items[k]["names"][language],
                                       ingredients=detail_terms(language, items[k]["ingredients"]),
                                       allergens=detail_terms(language, items[k]["allergens"])) for k in keys)
            elif intent == "COMPARE_DISHES":
                reply = " ".join(
                    label("compare_dish", item=priced([k]), description=items[k]["descriptions"][language],
                          diet=label("veg_label" if items[k]["vegetarian"] else "nonveg_label"))
                    for k in keys
                )
            else:
                listing = priced(keys) if intent == "ASK_PRICE" else ", ".join(
                    f'{items[k]["names"][language]}: {label("available" if items[k]["available"] else "unavailable_label")}'
                    for k in keys)
                reply = label("price", items=listing)
    elif intent in RECOMMENDATIONS:
        suggestion = contextual(db, session, intent, proposal, items, context, preferences, request, local, current,
                                memory, language)
        reply, recommended = suggestion.reply, suggestion.items
        if recommended:
            context["recommendations"] = [i["id"] for i in recommended]
        if suggestion.offer and not current["requires_confirmation"]:
            context["offer"] = {"ops": suggestion.offer, "kind": suggestion.kind, "at": time()}
        if state in {"IDLE", "BROWSING"}:
            state = "BROWSING"
    elif intent == "CLEAR_CART":
        cleared = clear_cart(db, session, current, context, memory, language)
        state, reply = cleared.state, cleared.reply
    elif intent in {"VIEW_CART", "GET_TOTAL"}:
        reply = label("cart" if intent == "VIEW_CART" else "total", items=summary(current["items"], language),
                      total=money(current["total_paise"])) if current["items"] else label("empty")
    elif intent == "REQUEST_CONFIRMATION" and pending:
        context["clarify"] = pending
        state, reply = "CLARIFICATION_REQUIRED", clarification(pending["ids"], pending.get("needs_quantity"))
    elif intent == "REQUEST_CONFIRMATION":
        problem, current = review_cart(db, sid)
        if problem:
            reply = label(problem)
            if current["items"]:
                state = "CART_ACTIVE"
        else:
            db.execute("""UPDATE carts SET pending_version=version, dispatch_at=NULL,
                          interruption_id=NULL, interruption_state=NULL WHERE session_id=?""", (sid,))
            context["review_challenge"] = uuid4().hex
            context["review_issued_at"] = time()
            state = "AWAITING_CONFIRMATION"
            reply = label("review", items=summary(current["items"], language), total=money(current["total_paise"]))
            checking = [i for i in current["items"] if "allergy_check:" in i["instruction"]]
            if checking:
                # Said before the question, so consent is given knowing the kitchen verifies first (never "safe").
                reply = label("d_review_allergy", items=engine.names_joined(
                    [engine.spoken_name({"names": i["names"]}, language) for i in checking], language)) + " " + reply
    elif intent == "CONFIRM_ORDER":
        # A still unresolved clarification must never be treated as consent.
        if pending:
            context["clarify"] = pending
            state, reply = "CLARIFICATION_REQUIRED", clarification(pending["ids"], pending.get("needs_quantity"))
        elif hold_seconds > 0:
            key, seconds = hold(db, session, hold_seconds)
            current = cart(db, sid)
            if seconds:
                state, reply = "DISPATCH_PENDING", label(key, seconds=round(seconds))
            else:
                state = "CART_ACTIVE" if current["items"] and not current["requires_confirmation"] else state
                reply = label(key)
        else:
            key, order = finalize(db, session)
            current = cart(db, sid)
            if order:
                state = "ORDER_CONFIRMED"
            elif current["items"] and not current["requires_confirmation"]:
                state = "CART_ACTIVE"
            reply = label(key, number=order["number"], status=label(order["status"])) if order else label(key)
    elif intent == "CANCEL_ORDER" and not current["requires_confirmation"]:
        key, order = customer_cancel(db, sid, session["last_order_id"])
        reply = label(key, number=order["number"], status=label(order["status"])) if order else label(key)
    elif intent in {"CANCEL_CONFIRMATION", "CANCEL_ORDER"}:
        # "Cancel the order" while a review is pending cancels the review: nothing has been placed yet.
        db.execute("UPDATE carts SET pending_version=NULL, dispatch_at=NULL WHERE session_id=?", (sid,))
        state, reply = ("CART_ACTIVE" if in_cart else "BROWSING"), label("staged_cancelled" if pending else "cancelled")
    elif intent == "CHECK_ORDER_STATUS":
        order = order_view(db, session["last_order_id"]) if session["last_order_id"] else None
        if order:
            reply = label("status", number=order["number"], status=label(order["status"]))
        elif current["items"]:
            # "What's in my order?" before anything was placed: the customer means the cart, not a kitchen status.
            intent, reply = "VIEW_CART", label("cart", items=summary(current["items"], language),
                                               total=money(current["total_paise"]))
        else:
            reply = label("no_order")
    else:
        reply = label({"REQUEST_HELP": "help", "GREETING": "greet", "SMALL_TALK": "small_talk"}.get(intent, "unknown"))
        named_now = [key for _, _, key in matches(spoken, items, False)[0]]
        if intent == "UNKNOWN_INTENT" and len(set(named_now)) == 1 and not pending:
            key = named_now[0]
            if has(spoken, "negated_add") or re.search(r"\b(no|not|don t|do not|without)\b", spoken):
                reply = negated_reply([key], items, current, context, language)  # Nothing changes this turn.
            elif (items[key]["available"] and not current["requires_confirmation"]
                  and getattr(getattr(provider, "last", None), "family", None) == "NONE"):
                # "My friend said the rava dosa is excellent": never an order, but a waiter would offer it.
                reply = label("offer_named", item=engine.spoken_name(items[key], language))
                context["offer"] = {"ops": [{"op": "add", "item": key, "qty": 1, "instruction": ""}], "kind": "suggestion",
                                    "at": time()}
        if pending:
            context["clarify"] = pending
            state = "CLARIFICATION_REQUIRED"

    if (reply in {label("unknown"), label("unknown_item")} and not handled and not advice
            and intent in MUTATIONS | {"UNKNOWN_INTENT"}):
        misses = context.get("misunderstood", 0) + 1
        context["misunderstood"] = misses
        if misses >= 2:
            # Do not ask for the same thing a third time: say what works, and that a person can help.
            reply = label("offer_staff_after_failures")
    else:
        context.pop("misunderstood", None)
    if (pending and "clarify" not in context and not proposal.resolves_pending
            and intent not in {"CANCEL_CONFIRMATION", "CANCEL_ORDER", "CLEAR_CART"}):
        context["clarify"] = pending
        state = "CLARIFICATION_REQUIRED"
    if dietary is not None and has(spoken, "dietary_safety"):
        reply = f'{reply} {label("dietary_staff")}'
    diet_diag = None
    if diet_pre is not None or diet_state["restrictions"] or diet_state["conflicts"] or \
            (context.get("dietary") or {}).get("limits"):
        if diet_pre is not None and diet_pre.suffix and diet_pre.proceed:
            reply = " ".join([reply, *diet_pre.suffix]) if handled or intent in MUTATIONS else " ".join(diet_pre.suffix)
        reply, diet_changed, diet_after = diet_turn.post_turn(diet_state, db, sid, items, language, money,
                                                              current_before, context, reply, memory)
        if diet_state["conflicts"] and diet_changed:
            state = "CART_ACTIVE" if cart(db, sid)["items"] else "BROWSING"
        diet_diag = {**(diet_pre.diagnostics if diet_pre is not None else {"activated": bool(diet_state["applied"])}),
                     "restrictions": [dict(r) for r in (context.get("dietary") or {}).get("restrictions", [])],
                     "limits": dict((context.get("dietary") or {}).get("limits", {})),
                     "applied": [{"id": a["id"], "status": a["status"], "notes": a["notes"]} for a in diet_state["applied"]],
                     "conflicts": [{"id": c["id"], "status": c["status"]} for c in diet_state["conflicts"]],
                     **diet_after}
    reply = prefix + reply
    if not cart(db, sid)["requires_confirmation"] and state != "ORDER_CONFIRMED":
        context.pop("review_challenge", None)
        context.pop("review_issued_at", None)
    remember(memory, context, current_before, cart(db, sid), language, intent, proposal, handled, advice,
             recommended, state, [key for _, _, key in matches(normalize(raw), items, False)[0]])
    db.execute("UPDATE customer_sessions SET context=?, state=?, language=? WHERE id=?",
               (json.dumps(context), state, language, sid))
    current = cart(db, sid)
    result = {"session_id": sid, "intent": intent, "transcript": raw, "assistant_message": reply,
            "speech_text": speech_text(reply, language),
            "language": language, "cart": current, "conversation_state": state, "recommended_items": recommended,
            "requires_clarification": state == "CLARIFICATION_REQUIRED",
            "requires_confirmation": current["requires_confirmation"] and state == "AWAITING_CONFIRMATION",
            "order": order}
    if dietary is not None or diet_diag is not None:
        result["dietary_safety"] = True  # Exact wording: never reworded by the enhanced profile (main.phrasable).
    # Analytics labels (analytics.py; popped by main before the response): what kind of dietary turn this was and
    # whether a preparation request reached the cart. Read from state already computed here; no extra work or calls.
    added_notes = {(l["item_id"], l["instruction"]) for l in current["items"] if l["instruction"]} - {
        (l["item_id"], l["instruction"]) for l in current_before["items"]}
    result["analytics"] = {"dietary": (diet_pre.diagnostics.get("kind") or "") if diet_pre is not None and
                           diet_pre.diagnostics.get("activated") else "",
                           "preparation": any(not t.startswith(("allergy", "intolerance:", "diet:"))
                                              for _, instruction in added_notes for t in instruction.split("|"))}
    if group_pre is not None:
        # Prices, quantities and dish names are exact: never reworded (main.phrasable); cloud languages are still
        # translated and verified.
        result["group_plan"] = group_pre.kind
    if "dispatch_in" in current:
        result["dispatch"] = {"seconds": current["dispatch_in"]}
    if diagnostics:
        plan = proposal.model_dump()
        if handled:
            plan["steps"] = handled.steps()
        result["diagnostics"] = {
            "normalized_transcript": normalize(raw), "plan": plan, "problem": problem,
            "transaction_rejection": rejected,
            "stage": ("llm_fallback" if fallback_used and fallback_used["accepted"] else "dialogue_planner" if handled
                      else "advice" if advice else "grounded_parser"),
            "fallback": fallback_used,
            "advisory": advisory_used or ({"intent": insight.intent, "outcome": "local_pipeline", "model_first": True,
                                          "reasons": insight.reasons, "latency_ms": insight.latency_ms,
                                          "validation": dict(reading_trace)} if reading_trace and insight else None),
            "meaning": meaning_diagnostics(provider, proposal),
            "restaurant_time": local.describe(),
            # ``suggestion`` can hold a plain menu item (the unavailable-dish alternative); only a Suggestion has these.
            "recommendation": getattr(suggestion, "diagnostics", None),
            "preferences": dict(preferences),
            "failure_category": failure_category(intent, problem, reply, label, provider, handled),
            "memory": mem.snapshot(memory, context, cart(db, sid), state, order),
            "dietary": diet_diag or {"activated": False},
            "group": group_pre.diagnostics if group_pre is not None else {"activated": False},
            "timing_ms": {"through_interpretation": round((understood - started) * 1000, 3),
                          "through_response": round((perf_counter() - started) * 1000, 3)},
        }
    return result


MAKE_VERBS = {"make", "prepare", "बना", "बनाओ", "बनाइए", "बनाइये", "बनाना", "बनाकर", "maadi", "banao", "bana"}
INSIGHT_INTENTS = {"MENU": "SHOW_MENU", "RECOMMEND": "RECOMMEND_FOOD", "POPULAR": "ASK_POPULAR",
                   "DESCRIBE": "ASK_INGREDIENTS", "PRICE": "ASK_PRICE", "AVAILABILITY": "ASK_AVAILABILITY",
                   "COMPARE": "COMPARE_DISHES", "PAIRING": "RECOMMEND_FOOD", "CART": "VIEW_CART", "TOTAL": "GET_TOTAL",
                   "STATUS": "CHECK_ORDER_STATUS", "STAFF": "CALL_STAFF", "GREETING": "GREETING",
                   "THANKS": "SMALL_TALK", "HELP": "REQUEST_HELP", "REVIEW": "REQUEST_CONFIRMATION"}
NEEDS_DISH = {"ASK_INGREDIENTS", "ASK_PRICE", "ASK_AVAILABILITY", "COMPARE_DISHES"}


def cart_counts(db, sid):
    return {(l["item_id"], l["instruction"]): l["quantity"] for l in cart(db, sid)["items"]}


def expected_counts(before, ops):
    """The cart the model's proposal describes, applied to ``before`` -- used only to check agreement."""
    after = dict(before)
    for op in ops:
        keys = [k for k in after if k[0] == op["item"]]
        if op["op"] == "remove" and op.get("qty") is not None and keys:
            # A counted removal takes that many off (from the line it names, else the first), never the whole dish.
            line = next((k for k in keys if k[1] == (op.get("instruction") or "")), keys[0])
            after[line] = max(0, after[line] - op["qty"])
        elif op["op"] == "remove":
            for k in keys:
                after.pop(k)
        elif op["op"] == "add":
            k = (op["item"], op.get("instruction") or "")
            after[k] = after.get(k, 0) + (op.get("qty") or 1)
        elif op["op"] == "set" and keys:
            after[keys[0]] = op["qty"]
        elif op["op"] == "modify" and keys:
            after[(op["item"], op["instruction"])] = after.pop(keys[0])
    return {k: v for k, v in after.items() if v}


# "Don't place the order yet", "do not send it", "not yet" before any review exists. Native review pending.
NOT_PLACING = re.compile(r"(?:^| )(?:don t|dont|do not|never|not) (?:\S+ ){0,2}(?:place|send|confirm|submit|finali[sz]e)"
                         r"(?= |$)|(?:^| )not yet(?= |$)|अभी नहीं|मत भेजो|ऑर्डर मत|ಇನ್ನೂ ಬೇಡ|ಕಳುಹಿಸಬೇಡಿ")


def conflicts_with_words(ops, lines, items, *texts):
    from .transaction_meaning import conflicts
    return conflicts(ops, lines, items, *texts)


def dish_totals(counts):
    """Servings per dish, whatever their preparation: what two readings must agree on."""
    out = {}
    for (key, _), quantity in counts.items():
        out[key] = out.get(key, 0) + quantity
    return {k: v for k, v in out.items() if v}


def apply_preferences(found, preferences, request, only_missing=False):
    """Validated preferences from hosted advice -> this turn's preferences and request. With ``only_missing`` the
    local reading wins wherever it said something itself."""
    keep = lambda key: not (only_missing and key in preferences and preferences.get(key) not in (None, False))
    for key in ("portion", "avoid_spicy", "likes_spicy", "vegetarian", "party"):
        if key in found and keep(key):
            preferences[key] = found[key]
    if found.get("avoid_spicy") and keep("likes_spicy"):
        preferences["likes_spicy"] = False
    if found.get("likes_spicy") and keep("avoid_spicy"):
        preferences["avoid_spicy"] = False
    if "budget_rupees" in found and keep("maximum_price_paise") and not request.get("table_budget_paise"):
        paise = found["budget_rupees"] * 100
        party = found.get("party") or preferences.get("party")
        if found.get("budget_scope") == "table" and party:
            request["table_budget_paise"] = paise
            preferences["maximum_price_paise"] = paise // int(party)
        else:
            preferences["maximum_price_paise"] = paise
    if found.get("split_spice") and not request.get("split_spice"):
        other = "spicy" if found["split_spice"] == "other_spicy" else "mild"
        request["split_spice"] = {"other": other, "self": "mild" if other == "spicy" else "spicy",
                                  "person": "your friend"}
    if found.get("category") and not request.get("category"):
        request["category"] = found["category"]


def same_direction(before, after, actions):
    """Does a cart change move every dish the way the plan says (more, fewer), and touch no other dish?"""
    def totals(counts):
        out = {}
        for (key, _), quantity in counts.items():
            out[key] = out.get(key, 0) + quantity
        return out
    was, now = totals(before), totals(after)
    wanted = {}
    for op in actions:
        key, have = op["item"], was.get(op["item"], 0)
        if op["op"] == "add":
            sign = 1
        elif op["op"] == "remove":
            sign = -1
        elif op["op"] == "set" and op.get("qty") is not None:
            sign = (op["qty"] > have) - (op["qty"] < have)
        else:
            sign = None  # A preparation change: no count direction to compare.
        wanted[key] = sign if key not in wanted or wanted[key] == sign else None
    moved = {key: (now.get(key, 0) > was.get(key, 0)) - (now.get(key, 0) < was.get(key, 0))
             for key in {*was, *now} if now.get(key, 0) != was.get(key, 0)}
    if not set(moved) <= set(wanted):
        return False
    return all(moved.get(key, 0) == sign for key, sign in wanted.items() if sign is not None)




def about_food_facts(raw, insight):
    """A turn about nutrition, allergens or diets is answered from the menu's facts, never by the model's own words:
    live 2026-12-13, Tamil "மொத்தம் எத்தனை கலோரி?" (total calories?) read as NONE got the model's "I don't have the
    calorie information", which is false."""
    from . import diet_reading
    english = getattr(insight, "english", None) or ""
    native = tuple(w for kind in ("kcal", "gram", "allergy") for words in lex.DIET_MARKERS[kind].values() for w in words)
    return (diet_reading.relevant(raw) or (english and diet_reading.relevant(english))
            or (not raw.isascii() and any(w in raw for w in native)))


def restore_turn(context, memory, saved):
    """Undo a rolled-back reading's changes to the session context and memory. ``memory`` stays the session's memory
    object (context["memory"]): restoring the context from its copy once put a different object there, so whatever
    the turn then committed (events, focus, the turn count) was never saved, and "how many calories in this?" or
    "one more of those" after a model-committed order lost what "this" was (dietary final pass, 2026-12-13; the same
    in f479c6a)."""
    context.clear(), context.update(saved[0]), memory.clear(), memory.update(saved[1])
    if "memory" in context:
        context["memory"] = memory


def use_insight(db, sid, raw, insight, items, current, context, memory, language, money, preferences, request,
                model_first=False, offers=(), phrased=False, original=None, trace=None):
    """Turn validated advice into (Outcome or None, ActionProposal or None). Read-only meaning is answered by the
    grounded engine; a change happens only when the local planner, reading the verified English rendering on its own,
    produces exactly the change the model described. Otherwise the change is read back as a question."""
    from copy import deepcopy
    from .intelligence import EDITS, corroborated, grounded_question, verify_gloss
    trace = {} if trace is None else trace  # What decided this reading (Intelligence Inspector, diagnostics).
    label = lambda key, **data: message(language, key, **data)
    names = lambda keys: engine.names_joined([engine.spoken_name(items[k], language) for k in keys], language)
    state = "CART_ACTIVE" if current["items"] else "BROWSING"
    from .dialogue import EVERYTHING as WHOLE, EXCEPT as SAVE_FOR
    if insight.intent == "CLEAR" and SAVE_FOR.search(normalize(original or raw)):
        return None, None  # "Remove everything except the coffee" read as a clear: the planner reads the exception.
    if insight.intent == "CLEAR" and not insight.mention_only:
        # The model's reading alone never empties a cart (explicit wordings were already cleared locally, before any
        # model): it is read back, and a "yes" next turn clears exactly the cart that was described.
        if not current["items"]:
            return Outcome("CLEAR_CART", label("already_empty"), state), None
        return offer_clear(current, context, language), None
    if insight.intent == "CANCEL":
        return None, None  # A placed order: the local, staff-bounded cancellation flow decides.
    if insight.negated and insight.intent in EDITS and insight.actions:
        # "No coffee for me, add a masala dosa" / "instead of the masala dosa, a plain one": the refused dish is part
        # of a change the customer asked for. Answering only "shall I take the coffee off?" dropped the rest (Round 5
        # live runs, every language). A refused dish still in the cart joins the plan as a removal; the plan then goes
        # through the same corroboration or read-back as any change, so nothing happens that the words do not support.
        from dataclasses import replace as with_fields
        touched = {op["item"] for op in insight.actions}
        present = {line["item_id"] for line in current["items"]}
        removals = [{"op": "remove", "item": key, "qty": None, "instruction": None}
                    for key in dict.fromkeys(insight.negated) if key in present and key not in touched]
        insight = with_fields(insight, actions=[*removals, *insight.actions], negated=[])
    if insight.negated:
        return Outcome("UNKNOWN_INTENT", negated_reply(insight.negated, items, current, context, language), state), None
    if (insight.intent in EDITS and insight.actions and insight.cart_version is not None
            and insight.cart_version != current["version"]):
        # The model read an older cart (another change landed while it was thinking): its quantities describe a cart
        # that no longer exists, so they are never applied. The deterministic planner reads the live cart instead.
        return None, None
    if insight.intent in EDITS and insight.actions and not insight.mention_only and not current["requires_confirmation"]:
        from dataclasses import replace as with_fields
        from .intelligence import settle_quantities
        # Relative ("add one") vs absolute ("make it one") comes from the customer's words; the arithmetic is ours.
        settled, unclear, cued = settle_quantities(raw, insight, current["items"], items, original)
        insight = with_fields(insight, actions=settled)
        # The customer named a dish in full ("paneer tikka") and the model read only other dishes ("paneer butter
        # masala"). Neither its dish nor one sharing a word with it is ever offered or read back: unless the local
        # reading below agrees, the local pipeline answers for the dish actually named ("... isn't in your order").
        exact = {key for *_, key in matches(normalize(raw), items, False)[0]}
        named_otherwise = bool(exact) and not exact & {op["item"] for op in insight.actions}
        # Menu ambiguity is checked on the customer's OWN words before any model reading can commit or be read back:
        # "add a dosa" fits masala, plain and rava dosa, and the model's pick (Masala Dosa) is a guess (final5 a01,
        # model_corroborated). Only the cart, the dish in focus, or a dish just offered can narrow it to one.
        from .transaction_meaning import continuation, varieties
        # Only a continuation ("another dosa", "one more", "ഒരു ദോശ കൂടി" rendered "one more dosa") refers to the dosa
        # in the cart or in focus. A new "give me one dosa" is settled only by a dish just offered or suggested
        # (docs/REAL_WORLD_VOICE.md: the cart's Rava Dosa was added to a later, generic request).
        if (any(op["op"] in {"add", "modify"} for op in insight.actions)
                and not any(op.get("preparation") or op.get("instruction") for op in insight.actions)
                and any(preparation_of(normalize(words)) for words in (raw, original) if words)):
            # "एक नींबू सोडा with salt करना": the words ask for a preparation and the reading has none (it lost the
            # salt on 3050, docs/REAL_WORLD_VOICE.md). Never committed; the planner / local pipeline reads the words.
            trace["decision"] = "preparation_dropped"
            return None, None
        continuing = any(continuation(words) for words in (raw, original) if words)
        nearby = (({l["item_id"] for l in current["items"]} | set(memory.get("focus") or [])
                   | set(memory.get("recommended") or []) | set(offers)) if continuing
                  else set(mem.fresh_suggestions(memory)) | set(mem.just_added(memory)) | set(offers))
        for op in insight.actions:
            options = [] if op["op"] != "add" or op.get("replacing") else varieties(original or raw, op["item"], items)
            if options and set(options) & nearby != {op["item"]}:
                trace.update(decision="ambiguous_dish", varieties=options)
                if original is None:
                    return None, None  # The local pipeline reads these words itself and asks which one.
                return ask_variety(options, op, items, context, language), None
        if model_first and original is not None and raw == original:
            # A cloud-language turn whose rendering failed verification (main.respond, tentative): the planner cannot
            # read these words at all, and nothing this turn does is committed -- the caller rolls it back and reads
            # the change back as a question, direction-checked against the customer's words (guard_offer).
            trace["decision"] = "tentative_read_back"
            supported, why_not = corroborated(raw, insight, items, current["items"], memory, offers, original)
            trace.update(supported=supported, objections=why_not[:6], unclear=bool(unclear),
                         against=conflicts_with_words(insight.actions, current["items"], items, raw))
            if supported and not unclear and not conflicts_with_words(insight.actions, current["items"], items, raw):
                from .intelligence import bounded_by_words
                ops = bounded_by_words(raw, insight.actions, current["items"])
                # "കോഫി വേണ്ട, ഒരു മസാല ദോശ ചേർക്കൂ" (no coffee, add a dosa) with a coffee ordered: the refused dish
                # leaves the order too. Only ever read back as a question here (Round 5); "yes" does both.
                held_lines = {line["item_id"] for line in current["items"]}
                ops += [{"op": "remove", "item": key, "qty": None, "instruction": None}
                        for key in insight.negated if key in held_lines
                        and not any(op["item"] == key for op in ops)]
                return commit_plan(db, sid, ops, items, current, memory, language, money, False, context), None
        elif model_first:
            # Whole-instruction validation (docs/TRANSACTION_RELIABILITY.md). Dish and number corroboration alone is
            # not enough: "add two coffees and one idli, actually just one coffee" read without its correction has
            # every dish and number in the words, and was committed live (2026-12-12). The deterministic planner reads
            # the same words in a savepoint, and the two readings are compared on the cart they would produce.
            from .dialogue import understood_fully
            from .transaction_meaning import COMPLEX, conflicts, held, signals as meaning_signals
            said = meaning_signals(raw, original)
            subtle = sorted(said & COMPLEX)  # Correction, negation, keep, exception, undo or a question.
            # A medium-confidence reading whose every quantity change is spelled out in the customer's words ("one
            # more", "take out two") needs no question; the dish and number checks below still apply in full.
            checked = with_fields(insight, confidence="high") if cued and insight.confidence == "medium" else insight
            supported, why_not = corroborated(raw, checked, items, current["items"], memory, offers, original)
            against = conflicts(insight.actions, current["items"], items, raw, original)
            if against:
                # "One coffee less" read as an addition: the operation goes the other way from the words.
                supported, why_not = False, [*why_not, *(f"direction:{key}" for key in against)]
            before, saved = cart_counts(db, sid), (deepcopy(context), deepcopy(memory))
            db.execute("SAVEPOINT local_reading")
            outcome = plan_turn(db, sid, raw, language, items, current, context, memory, money, None,
                                legacy_intent=lambda: ("UNKNOWN_INTENT", None))
            after = cart_counts(db, sid)
            changed = after != before
            complete = outcome is not None and outcome.state != "CLARIFICATION_REQUIRED" and changed
            model_after = expected_counts(before, insight.actions)
            agree = complete and dish_totals(after) == dish_totals(model_after)
            full = complete and understood_fully(raw, items)
            trace.update(signals=subtle, supported=supported, objections=why_not[:6], deterministic_complete=complete,
                         deterministic_full=full, agreed=agree)
            if agree and not full:
                # Agreement alone is not enough when both readings leave a dish the customer named untouched
                # ("remove one idli, add a vada and make the coffee two" read by both without the coffee).
                from .transaction_meaning import unaccounted
                changed_keys = {k for k in {*dish_totals(before), *dish_totals(after)}
                                if dish_totals(before).get(k) != dish_totals(after).get(k)}
                left_out = unaccounted([raw if original is None else original], changed_keys, items)
                trace["left_out"] = left_out
                if left_out:
                    trace["decision"] = "agreed_but_incomplete"
                    db.execute("ROLLBACK TO SAVEPOINT local_reading")
                    db.execute("RELEASE SAVEPOINT local_reading")
                    restore_turn(context, memory, saved)
                    return Outcome("UNKNOWN_INTENT", label("part_unclear", items=names(left_out)), state), None
            if agree or full or (complete and not supported and not subtle
                                 and same_direction(before, after, insight.actions)):
                # Both readings produce the same cart; or the planner read every part of the request and the model's
                # contradicting reading loses; or the model's reading was not supported anyway and the planner moves
                # the same dishes the same way. The committed result is the planner's (already validated in its
                # savepoint); its reply is composed from the committed cart.
                trace["decision"] = "agreed" if agree else "deterministic" if full else "deterministic_same_direction"
                db.execute("RELEASE SAVEPOINT local_reading")
                return outcome, None
            if outcome is not None and not changed and (subtle or not supported
                                                        or outcome.state == "CLARIFICATION_REQUIRED"):
                # The words themselves leave a real choice ("remove one item": which one?), name a dish that is not in
                # the order, or carry a correction the planner could not follow. Its own answer, never the model's guess.
                trace["decision"] = "deterministic_question"
                db.execute("RELEASE SAVEPOINT local_reading")
                return outcome, None
            local_ops = list(outcome.ops) if complete else []
            db.execute("ROLLBACK TO SAVEPOINT local_reading")
            db.execute("RELEASE SAVEPOINT local_reading")
            restore_turn(context, memory, saved)
            if supported and not unclear and not subtle and not complete:
                # Only the model read the turn, every part is in the customer's own words, and nothing in them could
                # change its meaning: the deterministic commit validates the rest.
                from .intelligence import bounded_by_words
                trace["decision"] = "model_corroborated"
                return commit_plan(db, sid, bounded_by_words(raw, insight.actions, current["items"]), items, current,
                                   memory, language, money, False, context), None
            if complete:
                # Two different readings and the planner understood only part of the request: neither is reliable
                # enough to commit. Ask about the one the customer's words support (direction-checked below).
                trace["decision"] = "readings_disagree"
                if not supported or subtle:
                    # The model's reading is unsupported, or the words carry a correction, negation, keep or exception
                    # that only the planner reads: the question offers the planner's reading, never the model's.
                    from dataclasses import replace as with_fields
                    insight = with_fields(insight, actions=local_ops)
            elif any(p.startswith(("unaccounted:", "other_dish_named:", "quantity_said_not_used:")) for p in why_not):
                # The model left out a dish the customer named, picked a different dish from the one named, or dropped
                # a count the customer said ("two idli" read as one): its reading is not the request. The local
                # pipeline reads the words themselves (and asks if it cannot).
                trace["decision"] = "local_pipeline"
                return None, None
            elif subtle and held(insight.actions, current["items"], items, raw, original):
                # "Leave the gobi manchurian alone" read as a removal: the words keep it. Say so; nothing changes.
                trace["decision"] = "held_by_the_words"
                kept = held(insight.actions, current["items"], items, raw, original)
                return Outcome("UNKNOWN_INTENT", label("kept_named", item=names(kept[:1])), state), None
            elif subtle:
                # A correction, negation, exception, undo or question that only the model read: the local pipeline
                # answers (it refuses negated orders, answers questions, and never runs an uncorrected request).
                trace["decision"] = "local_pipeline"
                return None, None
            guessed = [p.partition(":")[2] for p in why_not if p.startswith("which_dish")]
            if named_otherwise:
                return None, None
            if guessed:
                return ask_which(raw, insight.actions, guessed, items, current, context, language), None
        if named_otherwise:
            return None, None
        ok, _ = verify_gloss(raw, insight.english, items, language)
        if not model_first and ok and insight.english and insight.english != raw:
            before, saved = cart_counts(db, sid), (deepcopy(context), deepcopy(memory))
            db.execute("SAVEPOINT advisory_agreement")
            outcome = plan_turn(db, sid, insight.english, language, items, current, context, memory, money, None,
                                legacy_intent=lambda: ("UNKNOWN_INTENT", None))
            if (outcome is not None and outcome.state != "CLARIFICATION_REQUIRED"
                    and cart_counts(db, sid) != before
                    and cart_counts(db, sid) == expected_counts(before, insight.actions)):
                db.execute("RELEASE SAVEPOINT advisory_agreement")
                return outcome, None
            db.execute("ROLLBACK TO SAVEPOINT advisory_agreement")
            db.execute("RELEASE SAVEPOINT advisory_agreement")
            restore_turn(context, memory, saved)
        from .transaction_meaning import guard_offer, held, reversed_offer
        ops, absent = guard_offer(insight.actions, current["items"], items, raw, original)
        turned = [] if ops else reversed_offer(insight.actions, current["items"], items, raw, original)
        if turned:
            trace["decision"] = trace.get("decision") or "read_back_in_the_words_direction"
            ops = turned
        kept = [] if ops else held(insight.actions, current["items"], items, raw, original)
        if kept:
            # "Don't remove the coffee" read as "remove the coffee": the words keep it; say so, change nothing.
            trace["decision"] = trace.get("decision") or "held_by_the_words"
            return Outcome("UNKNOWN_INTENT", label("kept_named", item=names(kept[:1])), state), None
        if not ops:
            # Nothing worth asking about that keeps the direction of the request: a removal or reduction of a dish
            # that is not in the order is answered as exactly that, never as an offer to add it.
            trace["decision"] = trace.get("decision") or "nothing_to_offer"
            key = (absent or [op["item"] for op in insight.actions])[0]
            return Outcome("UNKNOWN_INTENT", label("missing_named", item=names([key])) if key not in {
                line["item_id"] for line in current["items"]} else label("correction_unclear"), state), None
        context["offer"] = {"ops": ops, "kind": "edit", "at": time(), "version": current["version"]}
        replaced = [op for op in ops if op.get("replace")]
        if replaced:
            added = [op["item"] for op in ops if op["op"] == "add"]
            reply = label("offer_replace", old=names([op["item"] for op in replaced]), new=names(added))
        else:
            reply = offer_text(ops, items, language, current["items"])
        return Outcome("UNKNOWN_INTENT", reply, state), None
    if insight.intent in {"REVIEW", "PLACE_ORDER"} and not current["items"]:
        # Nothing to review: a repeated "Yes, confirm" after placing was answered "your order is empty" instead of
        # the local pipeline's idempotent "order DF-0001 was already placed" (Round 5 smoke test, enhanced profile).
        return None, None
    mapped = INSIGHT_INTENTS.get(insight.intent)
    if model_first and insight.intent == "PLACE_ORDER" and current["items"]:
        mapped = "REQUEST_CONFIRMATION"  # Shows the review; placing it still needs the deliberate confirmation.
    if (model_first and mapped == "GREETING" and current["items"]
            and set(lex.fold(raw).split()) & set(lex.ORDER_WORDS)):
        # Live 2026-12-13: Malayalam "ഓർഡർ ചെയ്യൂ" (order it), rendered "Order", was read as a greeting with a dish in
        # the cart. A turn that names the order is never a greeting: the review, which places nothing by itself.
        mapped = "REQUEST_CONFIRMATION"
    if model_first and insight.confidence == "low":
        mapped = None  # An unsure reading never overrides the local pipeline.
    if mapped and not (mapped in NEEDS_DISH and not insight.dishes):
        apply_preferences(insight.preferences, preferences, request)
        if insight.intent == "PAIRING":
            paired = advise(insight.english, "en-IN" if language == "en-IN" else language, items, preferences,
                            {l["item_id"] for l in current["items"]}, memory, money) if insight.english else None
            if paired is not None and paired.reply:
                return Outcome(paired.intent, paired.reply, state), None
        references = tuple(DishReference(item_id=k) for k in insight.dishes[:4])
        return None, ActionProposal(intent=mapped, language=language, references=references,
                                    options=tuple(insight.dishes[:4]))
    if insight.intent == "NONE" and not insight.actions and has(normalize(raw), "review"):
        # "Tell me my order" read as nothing in particular: an explicit read-back request is the local pipeline's.
        return None, None
    if (model_first and phrased and (insight.intent == "NONE" or insight.mention_only) and not insight.actions
            and insight.confidence != "low" and not about_food_facts(original or raw, insight)):
        from .intelligence import grounded_reply
        own = grounded_reply(insight.reply, insight, items, "en-IN", lex_dishes(raw, items))
        if own:  # "The vada was too oily" -> a fitting, fact-free reply rather than "Would you like a vada?"
            return Outcome("UNKNOWN_INTENT", own, state), None
    if insight.mention_only and len(insight.dishes) == 1 and not current["requires_confirmation"]:
        key = insight.dishes[0]
        if items[key]["available"] and key not in {l["item_id"] for l in current["items"]}:
            context["offer"] = {"ops": [{"op": "add", "item": key, "qty": 1, "instruction": ""}], "kind": "suggestion",
                                "at": time()}
            return Outcome("UNKNOWN_INTENT", label("mention_offer", item=names([key])), state), None
        if key in {l["item_id"] for l in current["items"]}:
            return Outcome("UNKNOWN_INTENT", label("nothing_more"), state), None  # "That's fine as it is."
        return Outcome("UNKNOWN_INTENT", label("mention_noted", item=names([key])), state), None
    said_dish = any(matches(normalize(raw), items, False))  # Includes generic words ("the dosa").
    if insight.mention_only and not insight.dishes and said_dish:
        return Outcome("UNKNOWN_INTENT", label("mention_generic"), state), None  # "My friend says the dosa is great"
    question = grounded_question(insight.clarification, items) if language == "en-IN" else None
    if question:
        return Outcome("UNKNOWN_INTENT", question, "CLARIFICATION_REQUIRED"), None
    if insight.intent in {"NONE", "THANKS"} and not insight.dishes and not said_dish and insight.confidence != "low":
        return Outcome("UNKNOWN_INTENT", label("nothing_more"), state), None  # "Nothing else for now."
    return None, None


def negated_reply(keys, items, current, context, language):
    """"Don't bring coffee": never an addition and never a silent removal. If the dish is already in the order, ask
    whether to take it off (a "yes" then removes exactly that dish); otherwise just acknowledge."""
    keys = [key for key in dict.fromkeys(keys) if key in items]
    if not keys:
        return message(language, "unknown")
    present = [key for key in keys if any(line["item_id"] == key for line in current["items"])]
    if present and not current["requires_confirmation"]:
        context["offer"] = {"ops": [{"op": "remove", "item": key, "qty": None, "instruction": None} for key in present],
                            "kind": "edit", "at": time()}
        return message(language, "offer_remove_named",
                       item=engine.names_joined([engine.spoken_name(items[k], language) for k in present], language))
    return message(language, "noted_without",
                   item=engine.names_joined([engine.spoken_name(items[k], language) for k in keys], language))


def ask_which(raw, ops, guessed, items, current, context, language):
    """The words fit more than one dish in the cart ("remove one dosa", "remove one item"): ask which, never act on
    the model's pick. The rest of the plan waits for the answer and then runs as one unit (dialogue.handle)."""
    from .intelligence import mentions
    in_cart = list(dict.fromkeys(l["item_id"] for l in current["items"]))
    options = [key for key in in_cart if mentions(raw, key, items)] or in_cart
    placeholder = "pending-choice"
    guess = guessed[0] or next((op["item"] for op in ops if op["op"] in {"remove", "set", "modify"}), None)
    plan = [{**op, "item": placeholder} if op["item"] == guess else dict(op) for op in ops]
    context["clarify"] = {"ids": options, "intent": "REMOVE_ITEM", "instruction": "", "references": [], "quantity": None,
                          "needs_quantity": False, "plan": plan, "hole": placeholder, "keep": False}
    names = engine.names_joined([items[key]["names"][language] for key in options], language, "or")
    return Outcome("UNKNOWN_INTENT", message(language, "clarify", items=names), "CLARIFICATION_REQUIRED")


def ask_variety(options, op, items, context, language):
    """"Add a dosa" with several dosas on the menu: ask which one; the quantity said waits with the question."""
    context["clarify"] = {"ids": list(options), "intent": "ADD_ITEM", "instruction": op.get("instruction") or "",
                          "references": [], "quantity": op.get("qty"), "needs_quantity": False}
    names = engine.names_joined([items[key]["names"].get(language) or items[key]["names"]["en-IN"]
                                 for key in options], language, "or")
    return Outcome("ADD_ITEM", message(language, "clarify", items=names), "CLARIFICATION_REQUIRED")


def offer_clear(current, context, language):
    """"I don't want any of these": ask before emptying the cart; a "yes" next turn clears exactly this version."""
    context["offer"] = {"ops": [{"op": "remove", "item": l["item_id"], "qty": None, "instruction": None}
                                for l in current["items"]], "kind": "clear", "version": current["version"], "at": time()}
    return Outcome("UNKNOWN_INTENT", message(language, "offer_clear", items=summary(current["items"], language)),
                   "CART_ACTIVE")


def answer_offer(text, offer, items):
    """The customer's answer to "Would you like that?" / "Shall I add ...?": ops to commit, "decline", or None
    (they moved on; the offer is dropped and never executed later)."""
    if not text:
        return None
    words = text.split()
    accepted = text in VOCABULARY["accept_offer"] or (
        len(words) <= 4 and any(text.startswith(f"{phrase} ") for phrase in VOCABULARY["accept_offer"] if " " in phrase or
                                phrase in {"yes", "yeah", "sure", "ok", "okay", "haan", "houdu", "ಹೌದು", "हाँ"})
        and not matches(text, items, False)[0] and not has(text, "decline_offer"))
    count = qty(text)
    referring = (count and 1 <= count <= 20 and len(words) <= 5 and not matches(text, items, False)[0]
                 and (has(text, "reference") or has(text, "ref_one") or has(text, "ref_group") or len(words) <= 2))
    ordinal = next((i for i, w in enumerate(("first", "second")) if has(text, w)), None)
    if offer.get("kind") == "alternatives":
        # "Change your two masala dosas to less spicy, or add two more?": the answer picks one plan.
        change = ordinal == 0 or any(w in words for w in ("change", "modify", "make", "replace", "switch", "those",
                                                          "existing", "बदल", "ಬದಲಿಸಿ", "ಬದಲಾಯಿಸಿ"))
        more = ordinal == 1 or has(text, "add") or has(text, "another") or any(
            w in words for w in ("more", "extra", "new", "और", "ಇನ್ನೂ", "aur"))
        if change != more:
            return [dict(op) for op in offer["groups"][0 if change else 1]]
        return "decline" if text in VOCABULARY["decline_offer"] else None
    if offer.get("kind") == "choice" and ordinal is not None and len(words) <= 5 and not matches(text, items, False)[0]:
        chosen = dict(offer["ops"][ordinal])
        chosen["qty"] = count if count and count > 1 else 1
        return [chosen]
    if offer.get("kind") == "choice" and (accepted or referring):
        return ("choose", count if referring else None, [op["item"] for op in offer["ops"]])
    if accepted:
        return [dict(op) for op in offer["ops"]]
    if text in VOCABULARY["decline_offer"]:
        return "decline"
    # "Two of that" / "make it two": the offered lead dish, with that quantity.
    if offer.get("kind") == "suggestion" and referring:
        lead = dict(offer["ops"][0])
        lead["qty"] = count
        return [lead]
    return None


SEMANTIC_COMMIT = 0.9     # family probability for a semantic-only cart edit to run without a read-back question
SEMANTIC_NONE_LIMIT = 0.05


def confident_edit(provider, intent):
    """A semantic-only edit runs directly (with the usual read-back of what changed) only when the model is very sure
    of the edit and gives almost no weight to "not a request". Otherwise DineFlow asks first."""
    last = getattr(provider, "last", None)
    if last is None or not last.scores:
        return False
    from .meaning import FAMILY_OF
    family = FAMILY_OF.get(intent)
    return last.scores.get(family, 0) >= SEMANTIC_COMMIT and last.scores.get("NONE", 1) <= SEMANTIC_NONE_LIMIT


def answers_choice(text, pending, context):
    menu_names = {k: {"aliases": context.get("_aliases", {}).get(k, [])} for k in pending["ids"]}
    words = set(text.split())
    if words & {"first", "second", "that", "this", "one", "pehla", "doosra", "modalu", "eradu"} and len(words) <= 4:
        return True
    return any(word in key.replace("-", " ").split() for key in pending["ids"] for word in words if len(word) > 2) \
        or bool(menu_names and len(words) <= 3 and not has(text, "add") and not has(text, "total"))


def offer_ops(intent, actions, instruction, items, lines):
    ops = []
    for key, count in actions:
        if key not in items:
            return []
        if intent == "ADD_ITEM":
            ops.append({"op": "add", "item": key, "qty": count or 1, "instruction": instruction or ""})
        elif intent == "REMOVE_ITEM":
            if not any(l["item_id"] == key for l in lines):
                return []
            ops.append({"op": "remove", "item": key, "qty": count, "instruction": None})
        elif intent == "CHANGE_QUANTITY":
            if count is None:
                return []
            if any(l["item_id"] == key for l in lines):
                ops.append({"op": "set", "item": key, "qty": count, "instruction": None})
            else:  # "Make coffee three only" with no coffee yet: the customer wants three.
                ops.append({"op": "add", "item": key, "qty": count, "instruction": ""})
        elif intent == "MODIFY_ITEM" and instruction:
            ops.append({"op": "modify", "item": key, "qty": None, "instruction": instruction, "from": None})
    return ops


def offer_text(ops, items, language, lines=None):
    """The read-back question for proposed changes. Mixed changes keep each verb ("remove 1 × Filter Coffee and add
    1 × Masala Dosa"), and whenever a dish already in the cart is changed the question also states the resulting
    quantities, computed by DineFlow from the live cart: the requested change is never confused with the result."""
    from .intelligence import resulting_counts
    text = offer_wording(ops, items, language)
    if lines is None or any(op["op"] == "modify" or op.get("replace") for op in ops):
        return text
    present = {l["item_id"] for l in lines}
    touched = list(dict.fromkeys(op["item"] for op in ops))
    if not (present & set(touched)) and len({op["op"] for op in ops}) == 1:
        return text  # Only new dishes: "Shall I add 2 × Idli?" already says the result.
    after = resulting_counts(lines, ops)
    result = [spoken_forms._record(f'{after[k]} × {engine.spoken_name(items[k], language)}',
                                   spoken_forms.counted(after[k], items[k], language)) for k in touched if k in after]
    if not result:
        return text
    from .dialogue import spoken_join
    return f'{text} {message(language, "offer_result", result=spoken_join(result, language))}'


def offer_wording(ops, items, language):
    label = lambda key, **data: message(language, key, **data)
    def entry(op, show_qty):
        if not (show_qty and op.get("qty")):
            return engine.spoken_name(items[op["item"]], language)
        if op.get("instruction"):  # "Shall I add 1 × Masala Chai (no sugar)?" -- the read-back says how it is made.
            return spoken_forms.line(op["qty"], items[op["item"]], language, op["instruction"], label(op["instruction"]))
        return spoken_forms._record(f'{op["qty"]} × {engine.spoken_name(items[op["item"]], language)}',
                                    spoken_forms.counted(op["qty"], items[op["item"]], language))
    names = lambda show_qty: engine.names_joined([entry(op, show_qty) for op in ops], language)
    if len({op["op"] for op in ops}) > 1 and all(op["op"] in {"add", "remove", "set"} for op in ops):
        verbs = {"add": "offer_part_add", "remove": "offer_part_remove", "set": "offer_part_set"}
        from .dialogue import join
        parts = [label("offer_part_set", item=engine.spoken_name(items[op["item"]], language),
                       quantity=spoken_forms.number(op["qty"], language)) if op["op"] == "set"
                 else label(verbs[op["op"]], items=entry(op, op["op"] == "add" or bool(op.get("qty")))) for op in ops]
        return label("offer_changes", changes=join(parts, language))
    kind = ops[0]["op"]
    if kind == "add":
        return label("offer_add", items=names(True))
    if kind == "remove":
        # A counted removal names its count ("Shall I remove 1 × Idli?"); removing the whole dish does not.
        if all(op.get("qty") for op in ops):
            return label("offer_remove", items=names(True))
        return label("offer_remove", items=names(False))
    if kind == "set":
        return label("offer_set", items=names(True))
    return label("offer_modify", items=names(False), preparation=label(ops[0]["instruction"]))


def contextual(db, session, intent, proposal, items, context, preferences, request, local, current, memory, language):
    """Recommendations and menu overviews from the contextual engine (recommend.py)."""
    filters = proposal.filters.model_dump(exclude_none=True)
    turn_preferences = {**preferences, **filters}
    if intent != "SHOW_MENU":
        preferences.update(filters)  # Browsing never changes remembered preferences; asking for advice does.
    if filters.get("category"):
        request = {**request, "category": filters["category"]}
    if proposal.cheaper:
        prior = context.get("recommendations", [])
        anchor = context.get("last_item") if context.get("last_item") in prior else next(iter(prior), None)
        if anchor in items:
            ceiling = items[anchor]["price_paise"] - 1
            turn_preferences["maximum_price_paise"] = min(ceiling, turn_preferences.get("maximum_price_paise", ceiling))
            preferences["maximum_price_paise"] = turn_preferences["maximum_price_paise"]
        request = {**request, "count": 3}
    cart_ids = [line["item_id"] for line in current["items"]]
    category_names = {key: dict(zip(("en-IN", "hi-IN", "kn-IN"), names)) for key, names in CATEGORIES.items()}
    sold = popular_items(db, session["restaurant_id"])
    if intent == "SHOW_MENU" and request.get("special"):
        intent = "RECOMMEND_FOOD"  # "What's today's special?" asks for the configured specialities, not the menu.
    if intent == "SHOW_MENU" or (request.get("period") and intent != "RECOMMEND_FOOD" and not turn_preferences.get("portion")):
        return engine.overview(items, turn_preferences, local, language, money, category_names, request=request)
    if intent == "ASK_POPULAR":
        result = engine.suggest(items, turn_preferences, local, cart_ids, memory, language, money,
                                sold=sold, specialities=SPECIALTIES, request={**request, "count": 1})
        # Genuine completed-order history (database.popular_items) names a bestseller; otherwise only a speciality.
        best = next((items[k] for k in sold if k in items and engine.hard_filter(items[k], turn_preferences, {}) is None),
                    None)
        special = next((items[k] for k in SPECIALTIES if k in items
                        and engine.hard_filter(items[k], turn_preferences, {}) is None), None)
        lead = best or special or (result.items[0] if result.items else None)
        if lead:
            result.items = [lead]
            result.offer = [{"op": "add", "item": lead["id"], "qty": 1, "instruction": ""}]
            result.reply = message(language, "popular_known" if best else "popular_unknown",
                                   item=engine.spoken_name(lead, language))
        return result
    if intent in {"FILTER_VEGETARIAN", "FILTER_NON_VEGETARIAN", "FILTER_BUDGET", "FILTER_CATEGORY"} and not request.get("count"):
        request = {**request, "count": 2}
    return engine.suggest(items, turn_preferences, local, cart_ids, memory, language, money,
                          sold=sold, specialities=SPECIALTIES, request=request)


def meaning_diagnostics(provider, proposal):
    last = getattr(provider, "last", None)
    return {"layer": "semantic" if getattr(provider, "semantic", False) else "sparse",
            "semantic_only_edit": proposal.semantic_only, **(last.describe() if last else {})}


def failure_category(intent, problem, reply, label, provider, handled):
    """Why a turn was not understood (docs/SEMANTIC_UNDERSTANDING.md). A/B (transcription, language) are reported
    by the speech endpoint; here the transcript has already reached the conversation engine."""
    last = getattr(provider, "last", None)
    if handled or (intent != "UNKNOWN_INTENT" and not problem and reply not in {label("unknown"), label("unknown_item"),
                                                                              label("offer_staff_after_failures")}):
        return None
    if problem in {"unknown_item"} or reply == label("unknown_item"):
        return "D_entity_not_recognised"
    if problem in {"ambiguous_line", "quantity", "unavailable", "unsupported_instruction", "missing_line"}:
        return "F_ambiguous_or_unsafe"
    if last is not None and last.family == "NONE":
        return "G_unsupported_or_no_request"
    return "C_intent_not_understood"


def lex_dishes(raw, items):
    from . import multilingual
    found, _ = matches(normalize(raw), items, False)
    return multilingual.dishes_in(raw, items) | {key for *_, key in found}
