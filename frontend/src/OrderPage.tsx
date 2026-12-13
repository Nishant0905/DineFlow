import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ShoppingBag } from 'lucide-react'
import { api, money, statuses, type Lang, type Order, localName } from './data'
import { preparationLabel, t } from './i18n'
import { StatusPill } from './components'

export default function OrderPage({ lang }: { lang: Lang }) {
  const { orderId } = useParams()
  const [order, setOrder] = useState<Order | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let alive = true
    let pending = false
    const load = async () => {
      if (pending) return
      pending = true
      try {
        const session = sessionStorage.getItem(`dineflow-order-${orderId}`)
        if (!session) throw new Error(t(lang, 'orderPrivate'))
        const result = await api<Order>(`/sessions/${session}/orders/${orderId}`)
        if (alive) {
          setOrder(result)
          setError('')
        }
      } catch (e) {
        if (alive) {
          const privateOrder = e instanceof Error && e.message === t(lang, 'orderPrivate')
          setError(privateOrder || (lang === 'en-IN' && e instanceof Error) ? (e as Error).message : t(lang, 'generic'))
        }
      } finally {
        pending = false
      }
    }
    void load()
    const timer = setInterval(load, 2500)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [orderId, lang])
  return (
    <main className="shell standalone">
      <section className="panel tracking" aria-labelledby="tracking-title">
        <div className="section-title">
          <span className="tile">
            <ShoppingBag size={22} />
          </span>
          <div>
            <h1 id="tracking-title">
              {t(lang, 'track')}
              {order && ` · ${order.number}`}
            </h1>
            {order && (
              <p>
                {t(lang, 'table')} {order.table_number}
              </p>
            )}
          </div>
        </div>
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        {!order && !error && <p role="status">{t(lang, 'loading')}</p>}
        {order && (
          <>
            <p aria-live="polite">
              <StatusPill status={order.status} lang={lang} />
            </p>
            {order.status !== 'CANCELLED' && (
              <ol className="tracking-steps">
                {statuses.slice(0, 5).map((status, index) => (
                  <li
                    className={index <= statuses.indexOf(order.status) ? 'reached' : ''}
                    key={status}
                    aria-current={status === order.status ? 'step' : undefined}
                  >
                    {t(lang, status)}
                  </li>
                ))}
              </ol>
            )}
            <ul className="tracking-lines">
              {order.items.map((line) => (
                <li key={line.id}>
                  <div>
                    <strong>
                      {line.quantity} × {localName(line.names, lang)}
                    </strong>
                    {line.instruction && <small>{preparationLabel(lang, line.instruction)}</small>}
                  </div>
                  <strong>{money(line.line_total_paise, lang)}</strong>
                </li>
              ))}
            </ul>
            <div className="totals">
              <p>
                <strong>{t(lang, 'total')}</strong>
                <strong>{money(order.total_paise, lang)}</strong>
              </p>
            </div>
          </>
        )}
        <Link to={order ? `/?table=${order.table_number}` : '/'} className="secondary">
          {t(lang, 'order')}
        </Link>
      </section>
    </main>
  )
}
