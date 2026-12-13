"""Menu-grounded recommendations: speciality leads, light / not-spicy options, pairings, similar dishes.

Every suggestion is computed from live menu rows -- availability, price, category, diet, ingredients --
plus restaurant-configured specialties and tags (``seed.SPECIALTIES``, ``seed.TAGS``). Nothing here
invents a sales ranking, an ingredient, a calorie count or a preparation time; when the configured data
cannot answer a question, the reply says so instead of guessing.
"""
from dataclasses import dataclass, field

from .language import message
from .understanding import has, matches, normalize


def alternative(item, items):
    """A genuinely available menu item to offer in place of one that's out of stock, grounded in
    the live menu data -- never a fabricated or hardcoded substitute. A dish's first-listed
    ingredient is its defining one (paneer, chicken, rice, ...), so the best match shares that
    (Paneer Tikka for Paneer Butter Masala, both "paneer" first); next best shares any ingredient
    at all; last resort is the same category and diet. The cheapest match breaks ties within a
    tier, since there's no better signal for which of several equally-grounded dishes to suggest."""
    ranked = similar(item, items, limit=1)
    return ranked[0] if ranked else None


def similar(item, items, limit=3):
    candidates = [i for i in items.values() if i["available"] and i["id"] != item["id"]]
    primary = item["ingredients"][0] if item["ingredients"] else None
    tiers = (
        [i for i in candidates if i["ingredients"] and i["ingredients"][0] == primary] if primary else [],
        [i for i in candidates if set(item["ingredients"]) & set(i["ingredients"])],
        [i for i in candidates if i["category"] == item["category"] and i["vegetarian"] == item["vegetarian"]],
    )
    ranked = []
    for tier in tiers:
        for candidate in sorted(tier, key=lambda i: i["price_paise"]):
            if candidate not in ranked:
                ranked.append(candidate)
    return ranked[:limit]


def tagged(item, tag):
    return tag in item.get("tags", ())


def pairings(item, items):
    """Configured pairings in either direction (coffee pairs with idli if either lists the other)."""
    keys = [t.removeprefix("pairs:") for t in item.get("tags", ()) if t.startswith("pairs:")]
    keys += [i["id"] for i in items.values() if f"pairs:{item['id']}" in i.get("tags", ())]
    return [items[k] for k in dict.fromkeys(keys) if k in items and items[k]["available"] and k != item["id"]]


def fits(item, preferences):
    ceiling = preferences.get("maximum_price_paise")
    return (item["available"]
            and (preferences.get("vegetarian") is None or preferences["vegetarian"] == item["vegetarian"])
            and (ceiling is None or item["price_paise"] <= ceiling)
            and not (preferences.get("avoid_spicy") and tagged(item, "spicy")))


@dataclass
class Advice:
    intent: str
    reply: str
    recommended: list = field(default_factory=list)  # menu item dicts, lead first
    focus: list = field(default_factory=list)


def lead_reply(pool, language, money):
    """One clear lead suggestion ("I'd recommend our masala dosa"), so "two of those" is unambiguous.

    ``pool`` is already filtered by the customer's preferences and ordered (configured specialty order,
    with dishes already in the cart moved last so the lead is something new)."""
    lead, others = pool[0], pool[1:]
    label = lambda key, **data: message(language, key, **data)
    item = f'{lead["names"][language]} ({money(lead["price_paise"])})'
    description = lead["descriptions"][language]
    if others:
        names = [i["names"][language] for i in others]
        joined = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {label('and')} {names[-1]}"
        reply = label("lead_specialty" if len(names) > 1 else "lead_specialty_one", item=item,
                      description=description, others=joined)
    else:
        reply = label("lead_only", item=item, description=description)
    return reply


def question_shaped(raw, text):
    return raw.rstrip().endswith("?") or has(text, "question") or text.split()[:1] in (["is"], ["are"], ["does"])


def priced(items, language, money):
    return ", ".join(f'{i["names"][language]} ({money(i["price_paise"])})' for i in items)


def advise(raw, language, items, preferences, in_cart, memory, money):
    """Answer pairing / similarity / light / not-spicy / describe questions, or return None."""
    text = normalize(raw)
    if not text:
        return None
    label = lambda key, **data: message(language, key, **data)
    hits, ambiguous = matches(text, items, False)
    named = [key for _, _, key in hits]
    if not named and ambiguous:
        options = set().union(*ambiguous.values())
        narrowed = [k for k in memory["focus"] + memory["mentioned"] + list(in_cart) if k in options]
        named = narrowed[:1]
    referenced = named or ([memory["focus"][-1]] if memory["focus"] and (has(text, "ref_group") or has(text, "ref_one")) else [])
    question = question_shaped(raw, text) or has(text, "recommend")
    if has(text, "pairing") and question and not has(text, "remove") and not has(text, "add"):
        if not referenced:
            return None
        item = items[referenced[0]]
        matched = [i for i in pairings(item, items) if fits(i, {**preferences, "maximum_price_paise": None})]
        if not matched:
            return Advice("RECOMMEND_FOOD", label("no_pairing", item=item["names"][language]), [], [item["id"]])
        # "Idli or medu vada would go nicely with a filter coffee": two names at most, prices only on a budget.
        from .recommend import capitalized, casual, names_joined
        chosen = matched[:2]
        names = (priced(chosen, language, money) if preferences.get("maximum_price_paise") is not None
                 else names_joined([casual(i, language) for i in chosen], language, "or"))
        return Advice("RECOMMEND_FOOD", label("pairing_options", item=casual(item, language), items=capitalized(names)),
                      chosen, [chosen[0]["id"]])
    if has(text, "similar") and referenced and not has(text, "add") and not has(text, "remove"):
        item = items[referenced[0]]
        # "Similar" means the same defining ingredient or the same course -- not merely a shared
        # garnish (cashews make a dessert no substitute for a curry).
        ranked = [i for i in similar(item, items, limit=len(items)) if fits(i, preferences) and (
            i["category"] == item["category"] or i["ingredients"][:1] == item["ingredients"][:1])][:3]
        if not ranked:
            return Advice("RECOMMEND_FOOD", label("no_similar", item=item["names"][language]), [], [item["id"]])
        reasons = []
        for other in ranked:
            shared = [x for x in item["ingredients"] if x in other["ingredients"]]
            if shared:
                from .language import detail_terms
                reasons.append(label("similar_reason", item=other["names"][language],
                                     price=money(other["price_paise"]), shared=detail_terms(language, shared[:2])))
            else:
                reasons.append(f'{other["names"][language]} ({money(other["price_paise"])})')
        return Advice("RECOMMEND_FOOD", label("similar_options", item=item["names"][language], items="; ".join(reasons)),
                      ranked, [ranked[0]["id"]])
    if (has(text, "spicy_plain") and not has(text, "mild") and question_shaped(raw, text) and referenced
            and not has(text, "add") and not has(text, "remove")):
        # "Is the dal tadka spicy?" -- answered only from the restaurant's own configured tag.
        item = items[referenced[0]]
        key = "is_spicy" if tagged(item, "spicy") else "not_spicy"
        reply = label(key, item=item["names"][language])
        if "mild" in item["customizations"]:
            reply += " " + label("mild_possible", items=item["names"][language])
        return Advice("ASK_INGREDIENTS", reply, [], [item["id"]])
    if has(text, "describe") and referenced and not has(text, "add"):
        keys = referenced
        reply = " ".join(label("describe_dish", item=items[k]["names"][language], price=money(items[k]["price_paise"]),
                               diet=label("veg_label" if items[k]["vegetarian"] else "nonveg_label"),
                               description=items[k]["descriptions"][language]) for k in keys)
        return Advice("COMPARE_DISHES", reply, [], keys)
    if has(text, "describe") and memory["recommended"] and not named and not has(text, "add"):
        ordinal = next((i for i, w in enumerate(("first", "second", "third")) if has(text, w)), None)
        if ordinal is not None and ordinal < len(memory["recommended"]) and memory["recommended"][ordinal] in items:
            key = memory["recommended"][ordinal]
            reply = label("describe_dish", item=items[key]["names"][language], price=money(items[key]["price_paise"]),
                          diet=label("veg_label" if items[key]["vegetarian"] else "nonveg_label"),
                          description=items[key]["descriptions"][language])
            return Advice("COMPARE_DISHES", reply, [], [key])
    if named:
        return None
    if has(text, "add") and not has(text, "light") and not has(text, "avoid_spicy"):
        return None
    if (has(text, "avoid_spicy") and not has(text, "remove")) or (
            has(text, "light") and (has(text, "recommend") or has(text, "add") or has(text, "add_soft")
                                    or len(text.split()) <= 6)):
        # A preference-shaped request: remembered by conversation (recommend.extract) and answered by the
        # contextual engine, which also weighs the time of day, budget and earlier preferences.
        return Advice("RECOMMEND_FOOD", None)
    return None
