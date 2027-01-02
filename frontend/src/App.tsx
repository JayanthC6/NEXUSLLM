import { lazy, type ReactNode } from 'react'
import { CurrencyProvider } from './context/CurrencyProvider'
import './context/currency.css'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import {
  PlaygroundContext,
  usePlaygroundState,
} from './context/playground-context'

const Overview = lazy(() => import('./pages/Overview'))
const Playground = lazy(() => import('./pages/Playground'))
const Providers = lazy(() => import('./pages/Providers'))
const Monitoring = lazy(() => import('./pages/Monitoring'))
const RequestLogs = lazy(() => import('./pages/RequestLogs'))
const CostUsage = lazy(() => import('./pages/CostUsage'))
const Settings = lazy(() => import('./pages/Settings'))
const ApiKeys = lazy(() => import('./pages/ApiKeys'))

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
