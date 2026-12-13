export type LanguageMode = Lang | 'auto'
// Native languages have hand-written UI text and replies; cloud-assisted ones (backend languages.py) appear only when
// the server's /capabilities lists them, with English UI text and replies localized by the server.
export type NativeLang = 'en-IN' | 'hi-IN' | 'kn-IN'
export type Lang = NativeLang | 'ml-IN' | 'ta-IN' | 'te-IN' | 'gu-IN' | 'mr-IN' | 'bn-IN' | 'pa-IN' | 'od-IN'
export type Localized = Record<NativeLang, string> & Partial<Record<Lang, string>>
export const localName = (names: Localized, lang: Lang) => names[lang] || names['en-IN']
export type Preparation = 'mild' | 'extra_spicy' | 'no_onion' | 'less_sugar' | 'no_sugar' | 'salted' | 'sweet' | 'extra_chutney'
// A stored note: '' (none), a restaurant option, "ask:<option>" when the kitchen has to confirm it, or several of these
// and dietary flags joined by "|" ("no_yogurt|no_dairy|intolerance:lactose", docs/DIETARY_INTELLIGENCE.md).
export type Instruction = string
export type Quality = 'restaurant_verified' | 'restaurant_estimate' | 'demo_estimate' | 'unknown'
/** Optional per-serving nutrition; an absent value is unknown (never zero). */
export type Nutrition = {
  serving_size?: number
  serving_unit?: 'g' | 'ml' | 'piece' | 'pieces' | 'plate' | 'bowl' | 'cup' | 'glass' | 'serving'
  kcal?: number
  protein_g?: number
  carbs_g?: number
  fat_g?: number
  fibre_g?: number
  sugar_g?: number
  sodium_mg?: number
  oil_ml?: number
  quality?: Quality
  source?: string
  updated_at?: string
}
/** Optional ingredient, preparation and dietary facts; an absent value is not recorded (never "free of"). */
export type FoodInfo = {
  main_ingredients?: string[]
  marinade?: string[]
  sauces?: string[]
  toppings?: string[]
  sides?: string[]
  cooking_method?: string
  cooking_medium?: string
  removable?: string[]
  substitutions?: Record<string, string>
  fixed?: string[]
  vegan?: boolean
  jain?: boolean
  jain_on_request?: boolean
  dairy?: boolean
  lactose?: 'contains' | 'trace' | 'none'
  gluten?: boolean
  egg?: boolean
  potential_allergens?: string[]
  cross_contact?: string[]
  allergen_info?: 'complete' | 'partial' | 'unknown'
  flour?: string
  base?: string
  quality?: Quality
  source?: string
  updated_at?: string
}
export type AllergyCheck = {
  id: number
  allergens: string
  status: 'PENDING' | 'VERIFIED' | 'REJECTED'
  decided_by?: string | null
  decided_at?: string | null
  note?: string
}
export type Status = 'NEW' | 'ACCEPTED' | 'PREPARING' | 'READY' | 'COMPLETED' | 'CANCELLED'
export type Item = {
  id: string
  names: Localized
  category: string
  description: string
  descriptions: Localized
  price_paise: number
  available: boolean
  vegetarian: boolean
  ingredients: string[]
  allergens: string[]
  customizations: Preparation[]
  diet?: Diet
  archived?: boolean
  aliases?: string[]
  nutrition?: Nutrition
  food_info?: FoodInfo
}
export type Diet = 'veg' | 'non_veg' | 'egg'
// The restaurant's preparation options, in the order the Manage screen offers them (backend language.PREPARATION_CODES).
export const preparations: Preparation[] = [
  'mild', 'extra_spicy', 'no_onion', 'less_sugar', 'no_sugar', 'salted', 'sweet', 'extra_chutney',
]
export type Menu = { categories: { id: string; names: Localized }[]; items: Item[] }
export type Line = {
  id: string
  item_id: string
  names: Localized
  quantity: number
  instruction: Instruction
  unit_price_paise: number
  line_total_paise: number
  allergy_check?: AllergyCheck
}
export type Cart = {
  items: (Line & { available: boolean })[]
  total_paise: number
  version: number
  requires_confirmation: boolean
  dispatch_in?: number
  hold_id?: string
  confirmation_state?: 'awaiting_confirmation' | 'holding' | 'recording' | 'processing' | 'cancelled' | 'dispatched'
}
export type Order = {
  id: string
  number: string
  status: Status
  table_number: number
  created_at: string
  updated_at: string
  total_paise: number
  items: Line[]
  /** Kitchen allergy verification: PENDING blocks preparation until authorised staff record the outcome. */
  allergy_verification?: 'PENDING' | 'VERIFIED' | 'REJECTED'
}
export type Reply = {
  diagnostics?: unknown
  intent: string
  language: Lang
  transcript: string
  assistant_message: string
  speech_text?: string
  // The language the reply's words are in (an unverified translation stays English and is spoken as English).
  speech_language?: Lang
  localized?: boolean
  cart: Cart
  recommended_items: Item[]
  order: Order | null
  requires_confirmation: boolean
  requires_clarification: boolean
  dispatch?: { seconds: number } | null
}
// A held order after spoken consent: still pending, placed, stopped, or cancelled just after dispatch.
export type DispatchResult = {
  state: string
  assistant_message: string | null
  speech_text?: string | null
  speech_language?: Lang
  order: Order | null
  cart: Cart
  language: Lang
  dispatch: { seconds: number } | null
}
// One row per registry language (backend languages.describe): the single source of truth for what a deployment offers.
export type SupportStatus = 'validated' | 'experimental' | 'unsupported'
export type LanguageDetail = {
  code: string
  name: string
  native: string
  enabled: boolean
  active: boolean
  offline: SupportStatus
  cloud: SupportStatus
  tier: 'native' | 'cloud'
  status: SupportStatus
  reason: string | null
  note: string
}
export type Capability = {
  languages?: string[]
  language_details?: LanguageDetail[]
  profile?: string
  intelligence?: { provider: string; mode: string; last_error?: string | null }
  /** "button" (deployment default) or "spoken_demo" (SPOKEN_CONFIRMATION=spoken; never production-safe). */
  confirmation?: { mode: 'button' | 'spoken_demo'; spoken_consent_places_order: boolean; production_safe: boolean }
  speech: {
    available: boolean
    message: string
    provider?: string
    model?: string
    automatic_detection?: boolean
    locales?: Partial<Record<Lang, { experimental: boolean; provider?: string }>>
    cloud?: { provider: string; model: string; usable?: boolean }
  }
  synthesis?: {
    provider: string | null
    locales: Lang[]
    server_locales?: Lang[]
    voice?: string | null
    cloud?: { provider: string; model: string; speaker: string; locales: Lang[]; usable?: boolean }
  }
  max_audio_bytes: number
  max_audio_seconds: number
}
export type Transcript = {
  transcript: string
  language?: Lang
  provider?: string
  diagnostics?: unknown
  needs_review: boolean
  confirmation_confident: boolean
  confirmation_receipt?: string
  interruption_id?: string
  transcription_ms?: number
  consent_report?: ConsentReport
}
/** The server's account of one recording heard during an order review (requested diagnostics only). */
export type ConsentReport = {
  transcript: string | null
  confirmation_mode: 'button' | 'spoken_demo'
  step: 'first' | 'second'
  verifier_decision: string | null
  approved_by: string[]
  overlap_score: number | null
  overlap_threshold: number
  outside_speech_s: number | null
  outside_limit_s: number
  overlap_reason: string | null
  rejection_reason: string | null
  result: 'receipt' | 'refused'
  recheck_seconds?: number
}
export const statuses: Status[] = ['NEW', 'ACCEPTED', 'PREPARING', 'READY', 'COMPLETED', 'CANCELLED']
export const transitions: Record<Status, Status[]> = {
  NEW: ['ACCEPTED', 'CANCELLED'],
  ACCEPTED: ['PREPARING', 'CANCELLED'],
  PREPARING: ['READY', 'CANCELLED'],
  READY: ['COMPLETED'],
  COMPLETED: [],
  CANCELLED: [],
}
export function money(paise: number, lang: Lang = 'en-IN') {
  return new Intl.NumberFormat(lang, {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: paise % 100 ? 2 : 0,
  }).format(paise / 100)
}
export class ApiError extends Error {
  constructor(
    message: string,
    public code: string,
    public status: number,
    public consentReport?: ConsentReport,
  ) {
    super(message)
  }
}
export async function api<T>(url: string, options?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api/v1' + url, {
      ...options,
      signal: options?.signal ?? AbortSignal.timeout(12000),
      // The custom header marks requests from DineFlow's own pages; the server requires it for cookie-authenticated
      // staff writes (a cross-site page cannot send it without a CORS preflight, which DineFlow never grants).
      headers: {
        'X-Requested-With': 'dineflow',
        ...(options?.body ? { 'Content-Type': 'application/json' } : {}),
        ...options?.headers,
      },
    })
  } catch (error) {
    if (options?.signal?.aborted) throw error
    throw new ApiError('Could not reach DineFlow. Check the connection and try again.', 'network', 0)
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new ApiError(
      error.detail ?? 'Something went wrong. Please try again.',
      error.code ?? 'request',
      response.status,
    )
  }
  return response.json()
}
export const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
})
