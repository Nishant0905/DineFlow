import json
from time import perf_counter
from uuid import uuid4

from .database import menu, popular_items
from .language import detail_terms, message, speech_text
from .ordering import OrderProblem, add, cart, finalize, invalidate, order_view, review_cart, set_line
from .seed import SPECIALTIES
from .understanding import MUTATIONS, RECOMMENDATIONS, has, normalize, propose, qty

def summary(lines, language):
    return ", ".join(
        f'{i["quantity"]} × {i["names"][language]}' +
        (f' ({message(language, i["instruction"])})' if i["instruction"] else "")
        for i in lines
    )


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
            if instruction not in item["customizations"]:
                raise OrderProblem("unsupported_instruction")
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



def recommendations(db, restaurant, intent, proposal, items, context):
    updates = proposal.filters.model_dump(exclude_none=True)
    # Browsing shows the menu while preserving preferences for future suggestions.
    preferences = updates if intent == "SHOW_MENU" else context.setdefault("preferences", {})
    if intent != "SHOW_MENU":
        preferences.update(updates)
    ceiling = preferences.get("maximum_price_paise")
    if proposal.cheaper:
        prior = context.get("recommendations", [])
        anchor = context.get("last_item") if context.get("last_item") in prior else next(iter(prior), None)
        if anchor not in items:
            return [], "cheaper_which"
        lower = items[anchor]["price_paise"] - 1
        ceiling = lower if ceiling is None else min(lower, ceiling)
        preferences["maximum_price_paise"] = ceiling
    diet, spice, category = (preferences.get(k) for k in ("vegetarian", "spice_preference", "category"))
    candidates = [i for i in items.values() if i["available"]
                  and (diet is None or diet == i["vegetarian"])
                  and (ceiling is None or i["price_paise"] <= ceiling)
                  and (not category or i["category"] == category)
                  and (not spice or spice in i["customizations"])]
    if not candidates:
        return [], "no_matches"
    if intent == "SHOW_MENU":
        return candidates[:5], "menu"
    if intent == "ASK_POPULAR":
        sold = popular_items(db, restaurant)
        if sold:
            ranked = [i for key in sold for i in candidates if i["id"] == key]
            if ranked:
                return ranked[:3], "popular"
    if proposal.cheaper:
        return sorted(candidates, key=lambda item: item["price_paise"])[:3], "recommend"
    specialties = [i for key in SPECIALTIES for i in candidates if i["id"] == key]
    if specialties:
        return specialties[:3], "no_sales" if intent == "ASK_POPULAR" else "specialties"
    return sorted(candidates, key=lambda item: item["price_paise"])[:3], "recommend"

def converse(db, session, raw, language, provider=None, *, context=None, locale_reason=None, diagnostics=False):
    started = perf_counter()
    sid = session["id"]
    if context is None:
        context = json.loads(session["context"])
    pending = context.pop("clarify", None)
    state = session["state"]
    current = cart(db, sid)
    items = {i["id"]: i for i in menu(db, session["restaurant_id"])}
    in_cart = {i["item_id"] for i in current["items"]}
    label = lambda key, **data: message(language, key, **data)
    item_list = lambda keys: ", ".join(items[k]["names"][language] for k in keys if k in items)
    priced = lambda keys: ", ".join(f'{items[k]["names"][language]} ({money(items[k]["price_paise"])})' for k in keys)
    recommended = []
    order = None
    proposal, problem = propose(raw, language, items, in_cart, context, pending, provider)
    understood = perf_counter()
    intent, instruction = proposal.intent, proposal.instruction
    if current["requires_confirmation"] and intent != "CONFIRM_ORDER" and has(normalize(raw), "hold_confirmation"):
        intent, problem = "CANCEL_CONFIRMATION", None
    actions = [(ref.item_id, ref.quantity) for ref in proposal.references]

    if state == "CLARIFICATION_REQUIRED":
        state = "AWAITING_CONFIRMATION" if current["requires_confirmation"] else ("CART_ACTIVE" if in_cart else "BROWSING")

    def clarification(ids, needs_quantity=False):
        if needs_quantity:
            return label("clarify_quantity")
        return label("clarify", items=item_list(ids)) if ids else label("unknown_item")

    def cancel_stale_review():
        if current["requires_confirmation"]:
            db.execute("UPDATE carts SET pending_version=NULL WHERE session_id=?", (sid,))

    if locale_reason == "explicit_request":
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
            staged = ", ".join(f"{count or 1} × {items[key]['names'][language]}" for key, count in actions)
            reply = label("staged", items=staged, question=reply)
    elif proposal.steps and intent in MUTATIONS:
        db.execute("SAVEPOINT compound_mutation")
        try:
            for step in proposal.steps:
                apply_mutation(db, sid, step.operation, [(ref.item_id, ref.quantity) for ref in step.references],
                               items, step.instruction)
        except OrderProblem as exc:
            db.execute("ROLLBACK TO compound_mutation")
            cancel_stale_review()
            state, reply = ("CART_ACTIVE" if in_cart else "BROWSING"), label(str(exc))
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
                db.execute("ROLLBACK TO mutation")
                cancel_stale_review()
                state = "CART_ACTIVE" if in_cart else "BROWSING"
                reply = label(str(exc))
                if pending:
                    context["clarify"] = pending
                    state = "CLARIFICATION_REQUIRED"
            else:
                invalidate(db, sid)
                current = cart(db, sid)
                state = "CART_ACTIVE" if current["items"] else "BROWSING"
                reply = label("updated", total=money(current["total_paise"]))
                if intent == "ADD_ITEM":
                    added = ", ".join(f"{count or 1} × {items[key]['names'][language]}"
                                      for key, count in consolidated.items())
                    reply = label("items_added", items=added, total=money(current["total_paise"]))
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
        recommended, template = recommendations(db, session["restaurant_id"], intent, proposal, items, context)
        keys = [i["id"] for i in recommended]
        if keys:
            context["recommendations"] = keys
        listing = ", ".join(
            f'{priced([i["id"]])} — {i["descriptions"][language]}' for i in recommended
        ) if intent != "SHOW_MENU" else priced(keys)
        reply = label(template, items=listing) if keys else label(template)
        if state in {"IDLE", "BROWSING"}:
            state = "BROWSING"
    elif intent == "CLEAR_CART":
        db.execute("DELETE FROM cart_items WHERE session_id=?", (sid,))
        invalidate(db, sid)
        state, reply = "BROWSING", label("cleared")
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
            db.execute("UPDATE carts SET pending_version=version WHERE session_id=?", (sid,))
            context["review_challenge"] = uuid4().hex
            state = "AWAITING_CONFIRMATION"
            reply = label("review", items=summary(current["items"], language), total=money(current["total_paise"]))
    elif intent == "CONFIRM_ORDER":
        # A still unresolved clarification must never be treated as consent.
        if pending:
            context["clarify"] = pending
            state, reply = "CLARIFICATION_REQUIRED", clarification(pending["ids"], pending.get("needs_quantity"))
        else:
            key, order = finalize(db, session)
            current = cart(db, sid)
            if order:
                state = "ORDER_CONFIRMED"
            elif current["items"] and not current["requires_confirmation"]:
                state = "CART_ACTIVE"
            reply = label(key, number=order["number"], status=label(order["status"])) if order else label(key)
    elif intent == "CANCEL_CONFIRMATION":
        db.execute("UPDATE carts SET pending_version=NULL WHERE session_id=?", (sid,))
        state, reply = ("CART_ACTIVE" if in_cart else "BROWSING"), label("staged_cancelled" if pending else "cancelled")
    elif intent == "CHECK_ORDER_STATUS":
        order = order_view(db, session["last_order_id"]) if session["last_order_id"] else None
        reply = label("status", number=order["number"], status=label(order["status"])) if order else label("no_order")
    else:
        reply = label({"REQUEST_HELP": "help", "GREETING": "greet", "SMALL_TALK": "small_talk"}.get(intent, "unknown"))
        if pending:
            context["clarify"] = pending
            state = "CLARIFICATION_REQUIRED"

    if (pending and "clarify" not in context and not proposal.resolves_pending
            and intent not in {"CANCEL_CONFIRMATION", "CLEAR_CART"}):
        context["clarify"] = pending
        state = "CLARIFICATION_REQUIRED"
    if not cart(db, sid)["requires_confirmation"] and state != "ORDER_CONFIRMED":
        context.pop("review_challenge", None)
    db.execute("UPDATE customer_sessions SET context=?, state=?, language=? WHERE id=?",
               (json.dumps(context), state, language, sid))
    current = cart(db, sid)
    result = {"session_id": sid, "intent": intent, "transcript": raw, "assistant_message": reply,
            "speech_text": speech_text(reply, language),
            "language": language, "cart": current, "conversation_state": state, "recommended_items": recommended,
            "requires_clarification": state == "CLARIFICATION_REQUIRED",
            "requires_confirmation": current["requires_confirmation"] and state == "AWAITING_CONFIRMATION",
            "order": order}
    if diagnostics:
        result["diagnostics"] = {
            "normalized_transcript": normalize(raw), "plan": proposal.model_dump(), "problem": problem,
            "timing_ms": {"through_interpretation": round((understood - started) * 1000, 3),
                          "through_response": round((perf_counter() - started) * 1000, 3)},
        }
    return result
