import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import Customer from './Customer'
import Device from './Device'
import { Header } from './components'
import { api, type Capability, type Lang, type LanguageMode } from './data'
import { isLang, offeredLanguages, t } from './i18n'
import Inspector from './Inspector'
import OrderPage from './OrderPage'
import { About, Kitchen } from './Staff'
import { Admin } from './AdminWorkspace'
import './styles.css'

function App() {
  const [mode, setMode] = useState<LanguageMode>(() => {
    const saved = localStorage.getItem('dineflow-lang')
    return isLang(saved) ? saved : 'auto'
  })
  const [resolved, setResolved] = useState<Lang>('en-IN')
  // What this deployment offers (enabled by its administrator and possible in the server's profile), from the
  // server's language registry. Until it answers, the selector shows only the offline languages and any saved choice.
  const [cap, setCap] = useState<Capability | null>(null)
  useEffect(() => {
    void api<Capability>('/capabilities')
      .then(setCap)
      .catch(() => {})
  }, [])
  const offered = useMemo(() => offeredLanguages(cap), [cap])
  useEffect(() => {
    // A remembered language this deployment no longer offers (say Tamil, saved under the enhanced profile, on an
    // offline server) falls back to automatic detection, never to a language the customer did not pick.
    if (offered && mode !== 'auto' && !offered.some((row) => row.code === mode)) setMode('auto')
  }, [offered, mode])
  const lang = mode === 'auto' ? resolved : mode
  useEffect(() => {
    document.documentElement.lang = lang
    localStorage.setItem('dineflow-lang', mode)
  }, [lang, mode])
  return (
    <BrowserRouter>
      <Header lang={lang} mode={mode} changeLanguage={setMode} offered={offered} />
      <Routes>
        <Route path="/" element={<Customer lang={lang} mode={mode} onResolved={setResolved} onFreshSession={() => {
          setMode('auto')
          setResolved('en-IN')
        }} />} />
        <Route path="/order/:orderId" element={<OrderPage lang={lang} />} />
        <Route path="/kitchen" element={<Kitchen />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="/admin/:section" element={<Admin />} />
        <Route path="/about" element={<About />} />
        <Route path="/device" element={<Device />} />
        <Route path="/inspect" element={<Inspector />} />
        <Route
          path="*"
          element={
            <main className="shell standalone">
              <h1>{t(lang, 'pageNotFound')}</h1>
              <Link to="/">{t(lang, 'order')}</Link>
            </main>
          }
        />
      </Routes>
      <footer className="site-footer shell">
        <span>DineFlow · Team Tempest</span>
        <Link to="/about">{t(lang, 'about')}</Link>
      </footer>
    </BrowserRouter>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
