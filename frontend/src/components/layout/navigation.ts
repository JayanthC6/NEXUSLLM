import { Orbit, TerminalSquare, Server, ChartNoAxesCombined, ScrollText, Banknote, KeyRound, SlidersHorizontal } from 'lucide-react'

export const navigation = [
  { to: '/', label: 'Overview', Icon: Orbit },
  { to: '/playground', label: 'LLM Playground', Icon: TerminalSquare },
  { to: '/providers', label: 'Providers', Icon: Server },
  { to: '/monitoring', label: 'Live Monitoring', Icon: ChartNoAxesCombined },
  { to: '/requests', label: 'Request Logs', Icon: ScrollText },
  { to: '/costs', label: 'Cost & Usage', Icon: Banknote },
  { to: '/api-keys', label: 'API Keys', Icon: KeyRound },
  { to: '/settings', label: 'Settings', Icon: SlidersHorizontal },
]

