# Conversation engine

The engine preserves the original transcript. A second representation normalizes Unicode, digits, whitespace and punctuation. Exact full aliases take priority. When an order or query cue permits fuzzy lookup, the matcher scores bounded contiguous spans against current menu aliases using compact text, conservative phonetic keys and character similarity. Exact matches elsewhere do not block recovery. Near-tied candidates require clarification. Strong fuzzy matches receive item-by-item readback. Generic dosa mentions offer available variants.

The existing fast path and resident sparse intent model still handle short requests. An explicit conjunction followed by a new action can produce ordered, typed cart steps. Same-turn corrections revise a pending add. An absolute quantity request in a later turn operates on the current cart. Ambiguous scope or unsupported compound syntax can require rephrasing. Consecutive operations execute within a savepoint and roll back together if one fails validation.

Recognized lines can be staged while a single unknown variant is resolved. The reply identifies staged quantities and the options. The cart stays unchanged until the answer resolves the staged plan. An unrelated cart edit preserves the outstanding question. An explicit cancellation can drop staged work.

Selection uses previous suggestions, active preferences, recent dishes and the current cart. Ranked items and prices come from SQLite. Bestseller claims require completed order evidence. With insufficient history, replies can suggest seeded house specialties. No language model has access to database, administrative or execution interfaces.

The compact parser and semantic classifier remain the release implementation. General fallback reasoning, unrestricted compound clauses and arbitrary customization combinations remain outside measured coverage.
