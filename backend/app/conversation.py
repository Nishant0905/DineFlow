import json
import re
import unicodedata
from difflib import SequenceMatcher

from .database import menu
from .language import BUDGETS, NUMBERS, WORDS, message
from .ordering import OrderProblem, add, cart, finalize, invalidate, order_view, review_cart, set_line
from .seed import CATEGORIES

INSTRUCTIONS = ("mild", "extra_spicy", "no_onion", "no_sugar")
MUTATIONS = {"ADD_ITEM", "REMOVE_ITEM", "CHANGE_QUANTITY", "MODIFY_ITEM"}


def normalize(value):
    chars = []
    for char in unicodedata.normalize("NFKC", value).casefold():
        if char == "\u093c":  # Devanagari loanwords are often written with or without nukta.
            continue
        if char == "&":
            chars.append(" and ")
        elif unicodedata.category(char) == "Nd":
            chars.append(str(unicodedata.decimal(char)))
        elif unicodedata.category(char)[0] in "LMN":
            chars.append(char)
        elif char not in "\u200b\u200c\u200d":
            chars.append(" ")
    return " ".join("".join(chars).split())


def spans(text, phrase):
    return [(m.start(1), m.end(1)) for m in re.finditer(r"(?:^| )(" + re.escape(phrase) + r")(?= |$)", text)]


VOCABULARY = {key: tuple(map(normalize, values.split("|"))) for key, values in WORDS.items()}
QUANTITIES = {normalize(word): number for number, values in enumerate(NUMBERS) for word in values.split("|")}
GENERIC = {
    "generic_dosa": ("masala-dosa", "plain-dosa", "rava-dosa"),
    "generic_biryani": ("veg-biryani", "chicken-biryani"),
    "generic_paneer": ("paneer-tikka", "paneer-butter-masala"),
    "generic_chicken": ("chicken-tikka", "chicken-biryani"),
    "generic_tikka": ("paneer-tikka", "chicken-tikka"),
}


def has(text, word):
    return any(spans(text, phrase) for phrase in VOCABULARY[word])


def qty(text):
    tokens = text.split()
    if "negative" in tokens or "minus" in tokens:
        return -1
    for token in reversed(tokens):
        if token.isdecimal():
            return min(int(token), 1000)
        if token in QUANTITIES:
            return QUANTITIES[token]
    return None


def budget(text):
    if not has(text, "budget"):
        return None
    bounds = [(a, b, phrase in VOCABULARY["inclusive"])
              for phrase in VOCABULARY["budget"] for a, b in spans(text, phrase)]
    candidates = [(m.start(), m.end(), int(m.group()))
                  for m in re.finditer(r"(?<!\S)\d{1,6}(?!\S)", text)]
    candidates.extend((a, b, value) for phrase, value in BUDGETS.items()
                      for a, b in spans(text, normalize(phrase)))
    if not candidates:
        return None
    (_, _, value), (_, _, inclusive) = min(
        ((candidate, bound) for candidate in candidates for bound in bounds),
        key=lambda pair: (max(pair[1][0] - pair[0][1], pair[0][0] - pair[1][1], 0),
                          -(pair[0][1] - pair[0][0]), -(pair[1][1] - pair[1][0])),
    )
    return value * 100 + int(inclusive)


def matches(text, items, fuzzy):
    hits = {}
    for item in items.values():
        for alias in {normalize(a) for a in item["aliases"]}:
            if alias:
                for interval in spans(text, alias):
                    hits.setdefault(interval, set()).add(item["id"])
    selected, claimed = [], []
    ambiguities = set()
    for a, b in sorted(hits, key=lambda hit: (-(hit[1] - hit[0]), hit)):
        if any(b > left and a < right for left, right in claimed):
            continue
        claimed.append((a, b))
        if len(hits[a, b]) == 1:
            selected.append((a, b, next(iter(hits[a, b]))))
        else:
            ambiguities.update(hits[a, b])
    for term, ids in GENERIC.items():
        for phrase in VOCABULARY[term]:
            for left, right in spans(text, phrase):
                if all(right <= a or left >= b for a, b in claimed):
                    ambiguities.update(key for key in ids if key in items)
    if selected or ambiguities or not fuzzy:
        return sorted(selected), ambiguities
    # Match only a near-exact multi-word dish or a long single-word alias.
    tokens = list(re.finditer(r"\S+", text))
    scores = {}
    for item in items.values():
        for alias in {normalize(a) for a in item["aliases"]}:
            words = len(alias.split())
            if len(alias) < 6:
                continue
            for i in range(len(tokens) - words + 1):
                a, b = tokens[i].start(), tokens[i + words - 1].end()
                if text[a] != alias[0] or abs((b - a) - len(alias)) > 2:
                    continue
                score = SequenceMatcher(None, text[a:b], alias).ratio()
                previous = scores.get(item["id"], (0, 0, 0))
                if score >= .86 and score > previous[0]:
                    scores[item["id"]] = (score, a, b)
    if not scores:
        return [], set()
    key = max(scores, key=lambda k: scores[k][0])
    score, a, b = scores[key]
    close = {k for k, (value, _, _) in scores.items() if score - value < .07}
    return ([(a, b, key)], set()) if len(close) == 1 else ([], close)


def intent_for(text, instruction, price_limit, category, exact):
    for token, intent in (
        ("status", "CHECK_ORDER_STATUS"), ("review", "REQUEST_CONFIRMATION"),
        ("clear", "CLEAR_CART"), ("allergy", "ASK_INGREDIENTS"), ("ingredients", "ASK_INGREDIENTS"),
        ("remove", "REMOVE_ITEM"),
    ):
        if has(text, token) and not (token == "ingredients" and category and not exact):
            return intent
    if instruction:
        return "ADD_ITEM" if exact and has(text, "add") else "MODIFY_ITEM"
    if has(text, "total") and price_limit is None:
        return "GET_TOTAL"
    if has(text, "quantity"):
        return "CHANGE_QUANTITY"
    if price_limit is not None:
        return "FILTER_BUDGET"
    for token, intent in (("price", "ASK_PRICE"), ("availability", "ASK_AVAILABILITY")):
        if has(text, token):
            return intent
    if exact and not has(text, "recommend") and not has(text, "browse"):
        return "ADD_ITEM"
    if has(text, "nonveg"):
        return "FILTER_NON_VEGETARIAN"
    if has(text, "veg"):
        return "FILTER_VEGETARIAN"
    if category:
        return "FILTER_CATEGORY"
    for token, intent in (("recommend", "RECOMMEND_FOOD"), ("browse", "SHOW_MENU"),
                          ("cart", "VIEW_CART"), ("help", "REQUEST_HELP"), ("add", "ADD_ITEM")):
        if has(text, token):
            return intent
    if exact:
        return "ADD_ITEM"
    return "GREETING" if has(text, "hello") else "UNKNOWN_INTENT"


def missing_clause(text, hits):
    """Reject partial mutations when a conjunction introduces a dish we could not match."""
    cuts = list(re.finditer(r" (?:and|और|aur|ಮತ್ತು|mattu|ಹಾಗೂ|haagu) ", text))
    start = 0
    for end, following in [(m.start(), m.end()) for m in cuts] + [(len(text), len(text))]:
        if cuts and not any(a < end and b > start for a, b, _ in hits):
            return True
        start = following
    return False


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


def spoken_quantity(raw, text):
    return -1 if re.search(r"(?:^|\s)[−-]\s*\d", raw) else qty(text)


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


def converse(db, session, raw, language):
    sid = session["id"]
    text = normalize(raw)
    context = json.loads(session["context"])
    pending = context.pop("clarify", None)
    state = session["state"]
    current = cart(db, sid)
    items = {i["id"]: i for i in menu(db, session["restaurant_id"])}
    in_cart = {i["item_id"] for i in current["items"]}
    label = lambda key, **data: message(language, key, **data)
    item_list = lambda keys: ", ".join(items[k]["names"][language] for k in keys)
    priced = lambda keys: ", ".join(f'{items[k]["names"][language]} ({money(items[k]["price_paise"])})' for k in keys)
    recommended = []
    order = None
    instruction = next((i for i in INSTRUCTIONS if has(text, i)), "")
    price_limit = budget(text)
    category = next((c for c in CATEGORIES if has(text, c)), None)
    allow_fuzzy = price_limit is None and (instruction or any(
        has(text, key) for key in ("add", "remove", "quantity", "price", "availability", "ingredients")
    ))
    hits, ambiguous = matches(text, items, allow_fuzzy)
    leftovers = list(text)
    for a, b, _ in hits:
        leftovers[a:b] = " " * (b - a)
    bare_order = bool(hits) and all(
        token.isdecimal() or token in QUANTITIES or token in {"a", "an", "and", "aur", "और", "ಮತ್ತು", "mattu", "please"}
        for token in "".join(leftovers).split()
    )
    grounded = bare_order or bool(ambiguous) or bool(hits) and has(text, "add")
    intent = intent_for(text, instruction, price_limit, category, grounded)
    if intent == "ADD_ITEM" and has(text, "negated_add"):
        intent = "UNKNOWN_INTENT"
    if text in VOCABULARY["confirm"]:
        intent = "CONFIRM_ORDER"
    elif text in VOCABULARY["cancel"]:
        intent = "CANCEL_CONFIRMATION"
    if not hits:
        for index, word in enumerate(("first", "second", "third")):
            options = context.get("recommendations", [])
            if index < len(options) and has(text, word):
                hits = [(0, len(text), options[index])]
                if intent == "UNKNOWN_INTENT":
                    intent = "ADD_ITEM"
                break
    if pending and len(hits) == 1 and hits[0][2] in pending["ids"] and intent in {"ADD_ITEM", "UNKNOWN_INTENT"}:
        intent, instruction = pending["intent"], pending["instruction"]
        actions = [(hits[0][2], pending["quantity"])]
        ambiguous = set()
    else:
        actions = []
        last_end = 0
        for a, b, key in hits:
            prefix = text[last_end:a]
            count = spoken_quantity(raw, prefix)
            if count is None and re.search(r"(?:^| )(?:give|get|bring) me to $", prefix):
                count = 2
            if len(hits) == 1 and count is None:
                suffix = re.sub(r"(?:^| )(?:दे दो|de do)(?= |$)", " ", text[b:])
                count = spoken_quantity(raw, suffix)
                if count is None and a == 0 and b == len(text) and text not in {normalize(x) for x in items[key]["aliases"]}:
                    count = spoken_quantity(raw, text)
            actions.append((key, count))
            last_end = b

    if state == "CLARIFICATION_REQUIRED":
        state = "AWAITING_CONFIRMATION" if current["requires_confirmation"] else ("CART_ACTIVE" if in_cart else "BROWSING")

    if intent in MUTATIONS or intent in {"ASK_PRICE", "ASK_AVAILABILITY", "ASK_INGREDIENTS"}:
        if intent in MUTATIONS - {"ADD_ITEM"}:
            ambiguous &= in_cart
            if not actions and not ambiguous and (has(text, "reference") or intent == "MODIFY_ITEM"):
                last = context.get("last_item")
                if len(in_cart) == 1 or last in in_cart and has(text, "reference"):
                    actions = [(last if last in in_cart else next(iter(in_cart)), spoken_quantity(raw, text))]
                elif not any(has(text, term) for term in GENERIC):
                    ambiguous = in_cart
        elif not actions and has(text, "reference") and context.get("last_item") in items:
            actions = [(context["last_item"], spoken_quantity(raw, text))]
        if len(ambiguous) == 1 and not actions and intent in MUTATIONS - {"ADD_ITEM"}:
            actions = [(next(iter(ambiguous)), spoken_quantity(raw, text))]
            ambiguous.clear()
        if ambiguous:
            ids = sorted(ambiguous)
            context["clarify"] = {"ids": ids, "intent": intent, "quantity": spoken_quantity(raw, text),
                                  "instruction": instruction}
            if intent in MUTATIONS and current["requires_confirmation"]:
                db.execute("UPDATE carts SET pending_version=NULL WHERE session_id=?", (sid,))
            state, reply = "CLARIFICATION_REQUIRED", label("clarify", items=item_list(ids))
        elif intent in {"ADD_ITEM", "REMOVE_ITEM"} and actions and missing_clause(text, hits):
            reply = label("unknown_item")
        elif not actions:
            reply = label("allergy" if has(text, "allergy") else "unknown_item")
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
                reply = label(str(exc))
            else:
                invalidate(db, sid)
                current = cart(db, sid)
                state = "CART_ACTIVE" if current["items"] else "BROWSING"
                reply = label("updated", total=money(current["total_paise"]))
                context["last_item"] = actions[-1][0]
            finally:
                db.execute("RELEASE mutation")
        else:
            keys = list(dict.fromkeys(k for k, _ in actions))
            context["last_item"] = keys[-1]
            if intent == "ASK_INGREDIENTS":
                reply = " ".join(label("ingredients", item=items[k]["names"][language],
                                       ingredients=", ".join(items[k]["ingredients"]),
                                       allergens=", ".join(items[k]["allergens"]) or label("unrecorded")) for k in keys)
            else:
                listing = priced(keys) if intent == "ASK_PRICE" else ", ".join(
                    f'{items[k]["names"][language]}: {label("available" if items[k]["available"] else "unavailable_label")}'
                    for k in keys)
                reply = label("price", items=listing)
    elif intent in {"SHOW_MENU", "RECOMMEND_FOOD", "FILTER_VEGETARIAN", "FILTER_NON_VEGETARIAN",
                    "FILTER_BUDGET", "FILTER_CATEGORY"}:
        vegetarian = False if has(text, "nonveg") else True if has(text, "veg") else None
        candidates = [i for i in items.values() if i["available"]
                      and (vegetarian is None or vegetarian == i["vegetarian"])
                      and (price_limit is None or i["price_paise"] < price_limit)
                      and (not category or i["category"] == category)]
        if intent == "SHOW_MENU":
            recommended = candidates[:5]
        else:
            # Surface a mix of categories and prefer substantial dishes within them.
            ranked = sorted(candidates, key=lambda i: -i["price_paise"])
            featured = list({c: next(i for i in ranked if i["category"] == c)
                             for c in CATEGORIES if any(i["category"] == c for i in ranked)}.values())
            recommended = (featured + [i for i in ranked if i not in featured])[:3]
        keys = [i["id"] for i in recommended]
        context["recommendations"] = keys
        reply = label("menu" if intent == "SHOW_MENU" else "recommend", items=priced(keys)) if keys else label("no_matches")
        if state in {"IDLE", "BROWSING"}:
            state = "BROWSING"
    elif intent == "CLEAR_CART":
        db.execute("DELETE FROM cart_items WHERE session_id=?", (sid,))
        invalidate(db, sid)
        state, reply = "BROWSING", label("cleared")
    elif intent in {"VIEW_CART", "GET_TOTAL"}:
        reply = label("cart" if intent == "VIEW_CART" else "total", items=summary(current["items"], language),
                      total=money(current["total_paise"])) if current["items"] else label("empty")
    elif intent == "REQUEST_CONFIRMATION":
        problem, current = review_cart(db, sid)
        if problem:
            reply = label(problem)
            if current["items"]:
                state = "CART_ACTIVE"
        else:
            db.execute("UPDATE carts SET pending_version=version WHERE session_id=?", (sid,))
            state = "AWAITING_CONFIRMATION"
            reply = label("review", items=summary(current["items"], language), total=money(current["total_paise"]))
    elif intent == "CONFIRM_ORDER":
        # A still unresolved clarification must never be treated as consent.
        if pending:
            context["clarify"] = pending
            state, reply = "CLARIFICATION_REQUIRED", label("clarify", items=item_list(pending["ids"]))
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
        state, reply = ("CART_ACTIVE" if in_cart else "BROWSING"), label("cancelled")
    elif intent == "CHECK_ORDER_STATUS":
        order = order_view(db, session["last_order_id"]) if session["last_order_id"] else None
        reply = label("status", number=order["number"], status=label(order["status"])) if order else label("no_order")
    else:
        reply = label({"REQUEST_HELP": "help", "GREETING": "greet"}.get(intent, "unknown"))
        if pending:
            context["clarify"] = pending
            state = "CLARIFICATION_REQUIRED"

    db.execute("UPDATE customer_sessions SET context=?, state=?, language=? WHERE id=?",
               (json.dumps(context), state, language, sid))
    current = cart(db, sid)
    return {"session_id": sid, "intent": intent, "transcript": raw, "assistant_message": reply,
            "language": language, "cart": current, "conversation_state": state, "recommended_items": recommended,
            "requires_clarification": state == "CLARIFICATION_REQUIRED",
            "requires_confirmation": current["requires_confirmation"] and state == "AWAITING_CONFIRMATION",
            "order": order}
