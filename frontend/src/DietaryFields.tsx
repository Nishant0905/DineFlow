import { useState } from 'react'
import type { FoodInfo, Nutrition } from './data'

/** Optional nutrition, ingredient and dietary facts in the Add / Edit dish form (docs/DIETARY_INTELLIGENCE.md).
 * Every field may stay empty: an empty field is "not recorded", which the assistant says as unknown -- never as zero
 * and never as "free of". The server validates ranges and stamps the date of the change. */

const NUMBERS: [keyof Nutrition, string, number][] = [
  ['kcal', 'Calories (kcal)', 5000],
  ['protein_g', 'Protein (g)', 1000],
  ['carbs_g', 'Carbohydrates (g)', 1000],
  ['fat_g', 'Fat (g)', 1000],
  ['fibre_g', 'Fibre (g)', 1000],
  ['sugar_g', 'Sugar (g)', 1000],
  ['sodium_mg', 'Sodium (mg)', 20000],
  ['oil_ml', 'Cooking oil (ml)', 500],
]
const LISTS: [keyof FoodInfo, string][] = [
  ['main_ingredients', 'Main components'],
  ['marinade', 'Marinade'],
  ['sauces', 'Sauces'],
  ['toppings', 'Toppings'],
  ['sides', 'Sides served with it'],
  ['removable', 'Can be left out on request'],
  ['fixed', 'Cannot be left out'],
  ['potential_allergens', 'May contain (traces)'],
  ['cross_contact', 'Cross-contact risk'],
]
const FLAGS: [keyof FoodInfo, string][] = [
  ['vegan', 'Vegan'],
  ['jain', 'Jain as served'],
  ['jain_on_request', 'Jain on request (with removals)'],
  ['dairy', 'Contains dairy'],
  ['gluten', 'Contains gluten'],
  ['egg', 'Contains egg'],
]
const METHODS = ['steamed', 'griddled', 'deep_fried', 'shallow_fried', 'grilled', 'tandoor', 'simmered', 'dum', 'brewed',
  'stir_fried', 'baked', 'mixed', 'none'] as const
const QUALITY = [
  ['restaurant_verified', 'Verified by the restaurant'],
  ['restaurant_estimate', 'Restaurant estimate'],
  ['demo_estimate', 'Demonstration estimate'],
  ['unknown', 'Unknown'],
] as const
const UNITS = ['', 'g', 'ml', 'piece', 'pieces', 'plate', 'bowl', 'cup', 'glass', 'serving'] as const

const split = (text: string) => [...new Set(text.split(/[,\n]/).map((part) => part.trim()).filter(Boolean))]

export type DietaryValue = { nutrition: Nutrition; food_info: FoodInfo; problem: string }

/** The form section. ``onChange`` receives what to send: only recorded values; a problem blocks saving. */
export function DietaryFields({
  id,
  nutrition,
  foodInfo,
  onChange,
}: {
  id: string
  nutrition?: Nutrition
  foodInfo?: FoodInfo
  onChange: (value: DietaryValue) => void
}) {
  const [numbers, setNumbers] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      [...NUMBERS.map(([key]) => key), 'serving_size'].map((key) => [key, nutrition?.[key as keyof Nutrition]?.toString() ?? '']),
    ),
  )
  const [unit, setUnit] = useState<string>(nutrition?.serving_unit ?? '')
  const [nQuality, setNQuality] = useState<string>(nutrition?.quality ?? 'restaurant_estimate')
  const [nSource, setNSource] = useState(nutrition?.source ?? '')
  const [lists, setLists] = useState<Record<string, string>>(() =>
    Object.fromEntries(LISTS.map(([key]) => [key, ((foodInfo?.[key] as string[] | undefined) ?? []).join(', ')])),
  )
  const [subs, setSubs] = useState(
    Object.entries(foodInfo?.substitutions ?? {})
      .map(([from, to]) => `${from} = ${to}`)
      .join('\n'),
  )
  const [flags, setFlags] = useState<Record<string, string>>(() =>
    Object.fromEntries(FLAGS.map(([key]) => [key, foodInfo?.[key] === undefined ? '' : String(foodInfo[key])])),
  )
  const [text, setText] = useState<Record<string, string>>({
    cooking_method: foodInfo?.cooking_method ?? '',
    cooking_medium: foodInfo?.cooking_medium ?? '',
    lactose: foodInfo?.lactose ?? '',
    allergen_info: foodInfo?.allergen_info ?? 'unknown',
    flour: foodInfo?.flour ?? '',
    base: foodInfo?.base ?? '',
    quality: foodInfo?.quality ?? 'restaurant_estimate',
    source: foodInfo?.source ?? '',
  })

  function emit(next: {
    numbers?: Record<string, string>
    unit?: string
    nQuality?: string
    nSource?: string
    lists?: Record<string, string>
    subs?: string
    flags?: Record<string, string>
    text?: Record<string, string>
  }) {
    const n = next.numbers ?? numbers
    const l = next.lists ?? lists
    const f = next.flags ?? flags
    const x = next.text ?? text
    let problem = ''
    const nutritionOut: Nutrition = { quality: (next.nQuality ?? nQuality) as Nutrition['quality'] }
    for (const [key, label, max] of [...NUMBERS, ['serving_size', 'Serving size', 5000] as const]) {
      const raw = (n[key] ?? '').trim()
      if (!raw) continue
      const value = Number(raw)
      if (!/^\d{1,5}(?:\.\d{1,2})?$/.test(raw) || value > max || (key === 'serving_size' && value <= 0)) {
        problem = `${label}: enter a number from 0 to ${max}, or leave it empty if not known.`
        continue
      }
      ;(nutritionOut as Record<string, unknown>)[key] = value
    }
    const u = next.unit ?? unit
    if (u) nutritionOut.serving_unit = u as Nutrition['serving_unit']
    const source = (next.nSource ?? nSource).trim()
    if (source) nutritionOut.source = source
    const info: FoodInfo = {
      allergen_info: x.allergen_info as FoodInfo['allergen_info'],
      quality: x.quality as FoodInfo['quality'],
    }
    for (const [key] of LISTS) {
      const values = split(l[key] ?? '')
      if (values.length) (info as Record<string, unknown>)[key] = values
    }
    const substitutions: Record<string, string> = {}
    for (const line of (next.subs ?? subs).split('\n')) {
      if (!line.trim()) continue
      const [from, to] = line.split('=').map((part) => part.trim())
      if (!from || !to) problem = 'Substitutions: one per line, as "yogurt = lemon marinade".'
      else substitutions[from] = to
    }
    if (Object.keys(substitutions).length) info.substitutions = substitutions
    for (const [key] of FLAGS) if (f[key]) (info as Record<string, unknown>)[key] = f[key] === 'true'
    for (const key of ['cooking_method', 'cooking_medium', 'lactose', 'flour', 'base', 'source'] as const)
      if (x[key].trim()) (info as Record<string, unknown>)[key] = x[key].trim()
    onChange({ nutrition: nutritionOut, food_info: info, problem })
  }

  return (
    <details className="edit-description dietary-fields">
      <summary>Nutrition, recipe and dietary facts (optional)</summary>
      <p className="muted">
        Leave anything you do not know empty: the assistant then says it is not recorded. It never treats an empty value
        as zero or as “free of”.
      </p>
      <fieldset>
        <legend>Nutrition per serving</legend>
        <label>
          Serving size
          <input inputMode="decimal" id={`${id}-serving`} value={numbers.serving_size}
            onChange={(e) => { const v = { ...numbers, serving_size: e.target.value }; setNumbers(v); emit({ numbers: v }) }} />
        </label>
        <label>
          Serving unit
          <select value={unit} onChange={(e) => { setUnit(e.target.value); emit({ unit: e.target.value }) }}>
            {UNITS.map((u) => <option key={u} value={u}>{u || 'Not stated'}</option>)}
          </select>
        </label>
        {NUMBERS.map(([key, label]) => (
          <label key={key}>
            {label}
            <input inputMode="decimal" value={numbers[key]}
              onChange={(e) => { const v = { ...numbers, [key]: e.target.value }; setNumbers(v); emit({ numbers: v }) }} />
          </label>
        ))}
        <label>
          Data quality
          <select value={nQuality} onChange={(e) => { setNQuality(e.target.value); emit({ nQuality: e.target.value }) }}>
            {QUALITY.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label>
          Source
          <input maxLength={120} value={nSource} onChange={(e) => { setNSource(e.target.value); emit({ nSource: e.target.value }) }} />
        </label>
        {nutrition?.updated_at && <small className="muted">Last updated {nutrition.updated_at}</small>}
      </fieldset>
      <fieldset>
        <legend>Recipe and preparation</legend>
        {LISTS.map(([key, label]) => (
          <label key={key}>
            {label} (comma-separated)
            <input maxLength={600} value={lists[key]}
              onChange={(e) => { const v = { ...lists, [key]: e.target.value }; setLists(v); emit({ lists: v }) }} />
          </label>
        ))}
        <label>
          Substitutions the kitchen offers (one per line, “yogurt = lemon marinade”)
          <textarea maxLength={600} value={subs} onChange={(e) => { setSubs(e.target.value); emit({ subs: e.target.value }) }} />
        </label>
        <label>
          Cooking method
          <select value={text.cooking_method}
            onChange={(e) => { const v = { ...text, cooking_method: e.target.value }; setText(v); emit({ text: v }) }}>
            <option value="">Not stated</option>
            {METHODS.map((m) => <option key={m} value={m}>{m.replace('_', ' ')}</option>)}
          </select>
        </label>
        <label>
          Cooking medium
          <select value={text.cooking_medium}
            onChange={(e) => { const v = { ...text, cooking_medium: e.target.value }; setText(v); emit({ text: v }) }}>
            {['', 'oil', 'ghee', 'butter', 'water', 'none'].map((m) => <option key={m} value={m}>{m || 'Not stated'}</option>)}
          </select>
        </label>
        <label>
          Flour
          <input maxLength={80} value={text.flour}
            onChange={(e) => { const v = { ...text, flour: e.target.value }; setText(v); emit({ text: v }) }} />
        </label>
        <label>
          Base or batter
          <input maxLength={80} value={text.base}
            onChange={(e) => { const v = { ...text, base: e.target.value }; setText(v); emit({ text: v }) }} />
        </label>
      </fieldset>
      <fieldset>
        <legend>Dietary suitability</legend>
        {FLAGS.map(([key, label]) => (
          <label key={key}>
            {label}
            <select value={flags[key]}
              onChange={(e) => { const v = { ...flags, [key]: e.target.value }; setFlags(v); emit({ flags: v }) }}>
              <option value="">Unknown</option>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          </label>
        ))}
        <label>
          Lactose
          <select value={text.lactose} onChange={(e) => { const v = { ...text, lactose: e.target.value }; setText(v); emit({ text: v }) }}>
            {[['', 'Unknown'], ['contains', 'Contains'], ['trace', 'Trace'], ['none', 'None']].map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Completeness of allergy information
          <select value={text.allergen_info}
            onChange={(e) => { const v = { ...text, allergen_info: e.target.value }; setText(v); emit({ text: v }) }}>
            {[['unknown', 'Not recorded'], ['partial', 'Partial'], ['complete', 'Complete']].map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Data quality
          <select value={text.quality} onChange={(e) => { const v = { ...text, quality: e.target.value }; setText(v); emit({ text: v }) }}>
            {QUALITY.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label>
          Source
          <input maxLength={120} value={text.source}
            onChange={(e) => { const v = { ...text, source: e.target.value }; setText(v); emit({ text: v }) }} />
        </label>
        {foodInfo?.updated_at && <small className="muted">Last updated {foodInfo.updated_at}</small>}
      </fieldset>
    </details>
  )
}
