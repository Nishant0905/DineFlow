import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import Customer from './Customer'
import { Header } from './components'
import type { Lang, LanguageMode } from './data'
import { languages, t } from './i18n'
import OrderPage from './OrderPage'
import { About, Admin, Kitchen } from './Staff'
import './styles.css'

function App() {
  const [mode, setMode] = useState<LanguageMode>(() => {
    const saved = localStorage.getItem('dineflow-lang')
    return saved && Object.hasOwn(languages, saved) ? (saved as Lang) : 'auto'
  })
  const [resolved, setResolved] = useState<Lang>('en-IN')
  const lang = mode === 'auto' ? resolved : mode
  useEffect(() => {
    document.documentElement.lang = lang
    localStorage.setItem('dineflow-lang', mode)
  }, [lang, mode])
  return (
    <BrowserRouter>
      <Header lang={lang} mode={mode} changeLanguage={setMode} />
      <Routes>
        <Route path="/" element={<Customer lang={lang} mode={mode} onResolved={setResolved} onFreshSession={() => {
          setMode('auto')
          setResolved('en-IN')
        }} />} />
        <Route path="/order/:orderId" element={<OrderPage lang={lang} />} />
        <Route path="/kitchen" element={<Kitchen />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="/about" element={<About />} />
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
