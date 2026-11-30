/// <reference types="vite/client" />

export type LanguageMode = Lang | 'auto'
export type Lang = 'en-IN' | 'hi-IN' | 'kn-IN'
export type Localized = Record<Lang, string>
export type Instruction = '' | 'mild' | 'extra_spicy' | 'no_onion' | 'no_sugar'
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
  customizations: Instruction[]
}
export type Menu = { categories: { id: string; names: Localized }[]; items: Item[] }
export type Line = {
  id: string
  item_id: string
  names: Localized
  quantity: number
  instruction: Instruction
  unit_price_paise: number
  line_total_paise: number
}
export type Cart = {
  items: (Line & { available: boolean })[]
  total_paise: number
  version: number
  requires_confirmation: boolean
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
}
export type Reply = {
  diagnostics?: unknown
  intent: string
  language: Lang
  transcript: string
  assistant_message: string
  speech_text?: string
  cart: Cart
  recommended_items: Item[]
  order: Order | null
  requires_confirmation: boolean
  requires_clarification: boolean
}
export type Capability = {
  speech: { available: boolean; message: string; locales?: Partial<Record<Lang, { experimental: boolean }>> }
  synthesis?: { provider: string | null; locales: Lang[] }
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
  transcription_ms?: number
}
export const statuses: Status[] = ['NEW', 'ACCEPTED', 'PREPARING', 'READY', 'COMPLETED', 'CANCELLED']
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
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
  ) {
    super(message)
  }
}
export async function api<T>(url: string, options?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(API_BASE_URL + '/api/v1' + url, {
      ...options,
      signal: options?.signal ?? AbortSignal.timeout(12000),
      headers: { ...(options?.body ? { 'Content-Type': 'application/json' } : {}), ...options?.headers },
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
