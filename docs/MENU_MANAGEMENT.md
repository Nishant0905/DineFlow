# Menu management

Administrators manage the menu at **/admin → Menu management**. Kitchen staff may only switch a dish's availability.

## Adding a dish

**+ Add New Dish** opens one form. Only three fields are required:

| Field | Required | Used for |
| --- | --- | --- |
| Dish name (English) | yes | Display, voice matching, kitchen ticket |
| Category | yes | Browsing, "what drinks do you have?" |
| Price in rupees | yes | Stored in integer paise |
| Hindi / Kannada name | no | Display and replies in those languages. A missing name is shown and spoken in English. |
| Food type (veg / non-veg / contains egg / not stated) | no | Vegetarian filters. "Egg" counts as non-vegetarian for filtering. |
| Description | no | "Tell me about …" (shown as written in every language) |
| Ingredients, allergens | no | Ingredient and allergy questions; kitchen-to-confirm requests (below) |
| Other names customers use, any language | no | Exact voice matching, e.g. `lassi, आम लस्सी, మ్యాంగో లస్సీ` |
| Preparation options | no | What customers may ask for: less spicy, extra spicy, no onion, less sugar, no sugar, salted, sweet, extra chutney |
| Available now | no (default yes) | Ordering |

The dish works from the next request. There is no restart, retraining or rebuild. Every reader of the menu reads the database per turn:

- voice and text matching;
- questions;
- recommendations and budget suggestions;
- the cart;
- the kitchen;
- the Inspector.

The only menu-dependent cache, the model reading cache (two minutes), is cleared on every menu change. Speech recognition hints (Sarvam key terms) are also read from the database per request.

**Names in other scripts.** For the best voice recognition in a language, add the dish's name as customers say it, in that script, under "Other names".

Without it, a regional-language request for a new dish is still understood by the hosted model. But it is read back as a question ("Shall I add one Mango Lassi?") instead of being added at once. Nothing local corroborates an unfamiliar name, and a model reading alone never changes the cart.

This was verified live:
- Telugu without the name: read back as a question; "yes" then adds the dish.
- Telugu with the name added: added at once.

## Editing

**Edit** offers the same fields, which change in place:
- Names, price, category, food type, description, ingredients, allergens and options are replaced.
- "Other names" are added to the names the dish is already recognised by, which the form lists.

Price changes:
- A cart holding the dish is re-priced when reviewed. The customer hears "prices changed" and reviews again.
- Placed orders keep the price they were placed at (`order_items.unit_price_paise`).

## Archive, restore, delete

- **Archive** removes a dish from the customer menu, listings, recommendations and ordering, and keeps every past order intact.
  - An archived dish is also stored unavailable, so an older release never offers it either.
  - A customer cart still holding it shows it as unavailable. Review then refuses it, so it is never sent.
- **Restore** puts it back on the menu, available.
- **Delete** (API only: `DELETE /api/v1/admin/menu/{id}`) is allowed only for a dish that was never ordered and is in no cart, such as a typo or a test. Anything else answers 409 "Archive it instead".

## Preparation options and kitchen confirmation

Which options apply to which dish is the restaurant's configuration (`menu_items.customizations`). DineFlow never assumes that every option fits every dish.

If a customer asks for a known option that the dish does not list, it is kept only when the dish's own ingredient list mentions what the option is about. Example: "no onion" for a biryani whose ingredients include onion.

- Such a request is stored as `ask:<option>` and shown everywhere as "No onion (kitchen to confirm)":
  - on screen;
  - in the spoken reply;
  - on the kitchen ticket;
  - in the admin view;
  - in the Inspector.
- Anything else is refused as before (for example, "less spicy idli": the idli's ingredients mention no chilli).
- DineFlow adds no ingredient or allergy knowledge of its own.

## API

| Method | Path | Role |
| --- | --- | --- |
| GET | `/api/v1/admin/menu` | admin, kitchen (includes archived dishes) |
| POST | `/api/v1/admin/menu` | admin |
| PATCH | `/api/v1/admin/menu/{id}` | admin; kitchen for `available` only |
| POST | `/api/v1/admin/menu/{id}/archive`, `/restore` | admin |
| DELETE | `/api/v1/admin/menu/{id}` | admin, never-ordered dishes only |

## Schema

The schema changes are additive and idempotent (`database.migrate`):

- `menu_items.diet TEXT DEFAULT ''` and `menu_items.archived INTEGER DEFAULT 0`.
- A one-time data step (`preparation_options_2026_12`) appends the owner's example options to the demo dishes:
  - lime soda: salted and sweet;
  - coffee and chai: less sugar;
  - idli, vada and dosas: extra chutney.

  It never overwrites staff edits.

Tested on a copy of the 3050 database: orders, order lines, status history, prices, names and availability were unchanged. For the rollback procedure, see docs/REAL_WORLD_VOICE.md.
