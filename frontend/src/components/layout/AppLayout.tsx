import { Suspense, useEffect, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { useCurrency } from '../../context/currency-context'
import { useQuery } from '@tanstack/react-query'
import { Menu } from 'lucide-react'
import { gatewayApi } from '../../api/gateway'
import { Sidebar } from './Sidebar'
import { ThemeSwitcher } from './ThemeSwitcher'

export function AppLayout() {
  const [open, setOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const location = useLocation()
  useEffect(() => {
    if (!open) return
    const media = window.matchMedia('(max-width: 760px)')
    function closeOnDesktop() {
      if (!media.matches) setOpen(false)
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setOpen(false)
        menuButton.current?.focus()
      }
    }
    media.addEventListener('change', closeOnDesktop)
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      media.removeEventListener('change', closeOnDesktop)
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [open])
  const fx = useCurrency()
  const costPage = ['/', '/providers', '/monitoring', '/requests', '/costs'].includes(location.pathname)
  const showNotice = costPage && fx.preferred !== 'USD'
  const info = useQuery({ queryKey: ['gateway-info'], queryFn: ({ signal }) => gatewayApi.info(signal), staleTime: 60000 })
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => gatewayApi.health(signal), refetchInterval: 10000 })
  return (
    <div className="app-shell">
      <Sidebar open={open} onClose={() => setOpen(false)} version={info.data?.version}
        health={health.isError ? 'unreachable' : health.data?.status} />
      <main className="main-content">
        <div className="mobile-header">
          <button ref={menuButton} className="icon-button" aria-label="Open navigation" aria-controls="main-sidebar" aria-expanded={open} onClick={() => setOpen(true)}><Menu size={22} /></button>
          <strong>NexusLLM</strong>
          <ThemeSwitcher />
        </div>
        {info.data?.public_demo && info.data.demo_limits && (
          <div className="currency-notice" role="status">
            <span><strong>Public demo</strong> · {info.data.demo_limits.requests_per_24h} shared requests per 24-hour window.
              Shared demo activity is visible; prompts go to model providers. Do not enter sensitive data.</span>
          </div>
        )}
        {showNotice && (
          <div className={'currency-notice' + (fx.status === 'unavailable' ? ' warning' : '')} role="status">
            <span>{fx.status === 'ready'
              ? `Estimated costs in ${fx.currency} · ECB reference rate dated ${fx.date}. Historical amounts use this rate, not transaction-date rates.`
              : fx.status === 'loading'
                ? `Loading ${fx.preferred} reference rate. Showing USD for now.`
                : `${fx.preferred} reference rate unavailable. Showing original USD costs.`}
            </span>
            {fx.status === 'unavailable' && <button type="button" className="text-link" onClick={fx.refresh}>Retry rate</button>}
          </div>
        )}
        <Suspense fallback={<div className="panel panel-state" role="status">Loading page…</div>}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
