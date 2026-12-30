import type { CircuitsResponse, LiveMetrics, RequestHistoryResponse } from '../../types/gateway'
import { percent, providerName } from '../../utils/formatters'

interface Props {
  providers: string[]
  circuits: CircuitsResponse
  history?: RequestHistoryResponse
  metrics?: LiveMetrics
}

const states = {
  closed: 'Closed',
  half_open: 'Half-open',
  open: 'Open',
  unknown: 'Unknown',
} as const

export function RoutingOrbit({ providers, circuits, history, metrics }: Props) {
  const requests = history?.requests ?? []
  const last = requests.find(request =>
    request.success && !request.cache_hit && request.provider !== null && request.attempted_providers.length > 0
  )
  // Never infer current model configuration from a historical record.
  const observedModel = (name: string) => requests.find(r => r.provider === name && r.model)?.model
  const cache = metrics?.cache
  const cacheText = !cache ? 'Unavailable'
    : !cache.cache_enabled ? 'Disabled'
    : !cache.total_cache_lookups ? 'No lookups yet'
    : `${percent(cache.cache_hit_rate)} HIT`

  const nodes = providers.map((name, index) => {
    const right = name === 'groq' || (name !== 'gemini' && index % 2 === 1)
    const x = right ? 686 : 243
    const y = right ? 70 : 205
    const state = circuits.circuits[name]?.state ?? 'unknown'
    const active = last?.provider === name
    const color = state === 'open' ? 'var(--error)' : state === 'half_open' ? 'var(--warning)'
      : state === 'closed' ? 'var(--success)' : 'var(--muted)'
    return { name, x, y, right, state, active, color, model: observedModel(name) }
  })

  return (
    <div className="orbit-content">
      <div className="orbit-viewport">
        <svg viewBox="0 0 1000 280" className="orbit-svg" role="img" aria-label={`Gateway routing. ${nodes.map(n => `${providerName(n.name)} circuit ${states[n.state]}`).join('. ')}.`}>
          <defs>
            <radialGradient id="orbit-silver" cx="35%" cy="28%" r="72%">
              <stop offset="0" stopColor="#ffffff" />
              <stop offset=".32" stopColor="#cbd5e1" />
              <stop offset=".72" stopColor="#72849a" />
              <stop offset="1" stopColor="#334155" />
            </radialGradient>
            <radialGradient id="orbit-purple" cx="35%" cy="28%" r="72%">
              <stop offset="0" stopColor="#f5f3ff" />
              <stop offset=".37" stopColor="#a5a5fc" />
              <stop offset="1" stopColor="#4c46c8" />
            </radialGradient>
          </defs>
          <path className="orbit-guide" d="M500 12V228 M166 120H834" />
          <ellipse className="outer-orbit" cx="500" cy="156" rx="285" ry="112" />
          <path className="orbit-front" d="M230 120 A285 112 0 1 0 770 120" />
          <ellipse className="cache-orbit" cx="500" cy="125" rx="96" ry="36" />
          {nodes.map(({ name, x, y, state, active }) => (
            <path key={name} className={`connection ${state} ${active ? 'last-route' : ''}`}
              d={`M500 120 Q${(500 + x) / 2} ${y - 43} ${x} ${y}`} />
          ))}
          <circle className="planet" cx="500" cy="120" r="15" fill="url(#orbit-silver)" />
          <text className="orbit-name" x="500" y="97" textAnchor="middle">NexusLLM</text>
          <text className="orbit-mono" x="500" y="178" textAnchor="middle">Redis cache</text>
          {nodes.map(({ name, x, y, right, state, active, color, model }) => {
            const tx = right ? x + 30 : x - 32
            const anchor = right ? 'start' : 'end'
            return (
              <g key={name}>
                <title>{providerName(name)}: {states[state]}. {model ? `Last observed model: ${model}` : 'Model not reported in recent history.'}</title>
                <circle cx={x} cy={y} r={active ? 10 : 13} className="planet"
                  fill={active ? 'url(#orbit-purple)' : 'url(#orbit-silver)'}
                  stroke={state === 'closed' ? 'none' : color} strokeWidth={state === 'closed' ? 0 : 2} />
                <text className="orbit-name" x={tx} y={y - 6} textAnchor={anchor}>{providerName(name)}</text>
                <text className="orbit-mono" x={tx} y={y + 10} textAnchor={anchor}>{model ?? 'Model not reported'}</text>
                <text className="orbit-mono" x={tx} y={y + 26} textAnchor={anchor} fill={color}>● {states[state]}</text>
              </g>
            )
          })}
        </svg>
      </div>
      <div className="orbit-footer mono">
        <span title="Most recent successful non-cached provider route among displayed requests">
          {last ? `Last route: NexusLLM → ${last.attempted_providers.map(providerName).join(' → ')} (${last.model ?? 'model unknown'})` : 'Last route: No provider call observed in recent results'}
        </span>
        <span>CACHE RING: Redis · {cacheText}</span>
      </div>
    </div>
  )
}
