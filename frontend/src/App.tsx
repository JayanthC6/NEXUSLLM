import type { ReactNode } from 'react'
import { CurrencyProvider } from './context/CurrencyProvider'
import './context/currency.css'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import Overview from './pages/Overview'
import Playground from './pages/Playground'
import Providers from './pages/Providers'
import Monitoring from './pages/Monitoring'
import RequestLogs from './pages/RequestLogs'
import CostUsage from './pages/CostUsage'
import Settings from './pages/Settings'
import ApiKeys from './pages/ApiKeys'
import {
  PlaygroundContext,
  usePlaygroundState,
} from './context/playground-context'

function PlaygroundProvider({ children }: { children: ReactNode }) {
  const playground = usePlaygroundState()

  return (
    <PlaygroundContext.Provider value={playground}>
      {children}
    </PlaygroundContext.Provider>
  )
}

export default function App() {
  return (
    <CurrencyProvider>
      <PlaygroundProvider>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<Overview />} />
            <Route path="playground" element={<Playground />} />
            <Route path="providers" element={<Providers />} />
            <Route path="monitoring" element={<Monitoring />} />
            <Route path="requests" element={<RequestLogs />} />
            <Route path="costs" element={<CostUsage />} />
            <Route path="api-keys" element={<ApiKeys />} />
            <Route path="settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </PlaygroundProvider>
    </CurrencyProvider>
  )
}
