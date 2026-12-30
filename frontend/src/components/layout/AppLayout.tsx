import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Menu } from 'lucide-react'
import { gatewayApi } from '../../api/gateway'
import { Sidebar } from './Sidebar'
import { ThemeSwitcher } from './ThemeSwitcher'

export function AppLayout() {
  const [open, setOpen] = useState(false)
  const info = useQuery({ queryKey: ['gateway-info'], queryFn: ({ signal }) => gatewayApi.info(signal), staleTime: 60000 })
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => gatewayApi.health(signal), refetchInterval: 10000 })
  return (
    <div className="app-shell">
      <Sidebar open={open} onClose={() => setOpen(false)} version={info.data?.version}
        health={health.isError ? 'unreachable' : health.data?.status} />
      <main className="main-content">
        <div className="mobile-header">
          <button className="icon-button" aria-label="Open navigation" aria-expanded={open} onClick={() => setOpen(true)}><Menu size={22} /></button>
          <strong>NexusLLM</strong>
          <ThemeSwitcher />
        </div>
        <Outlet />
      </main>
    </div>
  )
}
