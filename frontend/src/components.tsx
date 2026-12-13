import { AudioLines, ChevronDown, Globe2, LayoutGrid, Plus, UtensilsCrossed } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import { type Item, type Lang, type LanguageMode, type Status, money, localName } from './data'
import { languages, nativeLanguages, t, type Offered } from './i18n'

export function Header({
  lang,
  mode,
  changeLanguage,
  offered,
}: {
  lang: Lang
  mode: LanguageMode
  changeLanguage: (mode: LanguageMode) => void
  /** The deployment's languages from /capabilities; null until the server answers. */
  offered: Offered[] | null
}) {
  const option = (code: Lang, label = languages[code]) => (
    <option key={code} value={code} lang={code}>
      {label}
    </option>
  )
  const group = (status: Offered['status'], key: 'validatedLanguages' | 'experimentalLanguages') => {
    const rows = offered?.filter((row) => row.status === status) ?? []
    return rows.length ? (
      <optgroup label={t(lang, key)} data-status={status}>
        {rows.map((row) => option(row.code, row.label))}
      </optgroup>
    ) : null
  }
  return (
    <header className="topbar">
      <div className="shell header-row">
        <Link to="/" className="brand" aria-label="DineFlow">
          <span className="brand-mark">
            <AudioLines size={21} />
          </span>
          <span>
            DineFlow<small>{t(lang, 'tagline')}</small>
          </span>
        </Link>
        <nav aria-label={t(lang, 'nav')} className="navigation">
          <NavLink to="/" end>
            <UtensilsCrossed size={16} />
            {t(lang, 'order')}
          </NavLink>
          <NavLink to="/kitchen">{t(lang, 'kitchen')}</NavLink>
          <NavLink to="/admin">{t(lang, 'manage')}</NavLink>
          <NavLink to="/about">{t(lang, 'about')}</NavLink>
        </nav>
        <label className="language">
          <Globe2 size={17} />
          <span className="sr-only">{t(lang, 'language')}</span>
          <select value={mode} onChange={(event) => changeLanguage(event.target.value as LanguageMode)}>
            <option value="auto">{t(lang, 'automatic')}</option>
            {offered ? (
              <>
                {group('validated', 'validatedLanguages')}
                {group('experimental', 'experimentalLanguages')}
              </>
            ) : (
              [...new Set<Lang>([...nativeLanguages, ...(mode === 'auto' ? [] : [mode])])].map((code) => option(code))
            )}
          </select>
          <ChevronDown size={14} />
        </label>
      </div>
    </header>
  )
}

export function StatusPill({ status, lang = 'en-IN' }: { status: Status; lang?: Lang }) {
  return <span className={`status status-${status.toLowerCase()}`}>{t(lang, status)}</span>
}

export function ItemCard({
  item,
  lang,
  disabled,
  add,
}: {
  item: Item
  lang: Lang
  disabled: boolean
  add: (id: string) => void
}) {
  return (
    <article className="item-card">
      <div className="item-top">
        <span className={`diet ${item.vegetarian ? '' : 'nonveg'}`}>
          {t(lang, item.vegetarian ? 'veg' : 'nonveg')}
        </span>
        <strong>{money(item.price_paise, lang)}</strong>
      </div>
      <h3>{localName(item.names, lang)}</h3>
      <p>{item.descriptions?.[lang] ?? t(lang, 'menuDescriptionUnavailable')}</p>
      <div className="item-action">
        <button
          className="secondary"
          type="button"
          disabled={disabled || !item.available}
          onClick={() => add(item.id)}
          aria-label={`${t(lang, 'add')} ${localName(item.names, lang)}`}
        >
          {item.available && <Plus size={15} />} {t(lang, item.available ? 'add' : 'unavailable')}
        </button>
      </div>
    </article>
  )
}

export function MenuTitle({ children }: { children: React.ReactNode }) {
  return (
    <div className="section-title">
      <span className="tile">
        <LayoutGrid size={20} />
      </span>
      {children}
    </div>
  )
}
