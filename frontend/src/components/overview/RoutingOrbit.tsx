import type {
  CircuitsResponse,
  LiveMetrics,
  RequestHistoryResponse,
} from '../../types/gateway'

import {
  percent,
  providerName,
} from '../../utils/formatters'

import './routing-orbit.css'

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

// Moving pulse with a gradually fading trail
function RoutePulse({ path }: { path: string }) {
  const particles = Array.from(
    { length: 13 },
    (_, index) => 12 - index
  )

  return (
    <g
      className="route-replay-pulse"
      aria-hidden="true"
    >
      {particles.map(index => {
        const delay = index * 0.012
        const end = 0.85 + delay

        const keyTimes =
          index === 0
            ? '0;0.85;1'
            : `0;${delay.toFixed(3)};${end.toFixed(3)};1`

        const keyPoints =
          index === 0
            ? '0;1;1'
            : '0;0;1;1'

        return (
          <circle
            key={index}
            r={3.2 - index * 0.18}
            fill="var(--accent)"
            opacity={1 - index * 0.065}
          >
            <animateMotion
              path={path}
              dur="2.5s"
              repeatCount="indefinite"
              calcMode="linear"
              keyPoints={keyPoints}
              keyTimes={keyTimes}
            />
          </circle>
        )
      })}
    </g>
  )
}

export function RoutingOrbit({
  providers,
  circuits,
  history,
  metrics,
}: Props) {
  const requests = history?.requests ?? []

  const last = requests.find(
    request =>
      request.success &&
      !request.cache_hit &&
      request.provider !== null &&
      request.attempted_providers.length > 0
  )

  const observedModel = (name: string) =>
    requests.find(
      r => r.provider === name && r.model
    )?.model

  const cache = metrics?.cache

  const cacheText = !cache
    ? 'Unavailable'
    : !cache.cache_enabled
      ? 'Disabled'
      : !cache.total_cache_lookups
        ? 'No lookups yet'
        : `${percent(cache.cache_hit_rate)} HIT`

  const nodes = providers.map((name, index) => {
    const right =
      name === 'groq' ||
      (name !== 'gemini' && index % 2 === 1)

    const x = right ? 686 : 243
    const y = right ? 70 : 205

    const state =
      circuits.circuits[name]?.state ?? 'unknown'

    const active = last?.provider === name

    const color =
      state === 'open'
        ? 'var(--error)'
        : state === 'half_open'
          ? 'var(--warning)'
          : state === 'closed'
            ? 'var(--success)'
            : 'var(--muted)'

    return {
      name,
      x,
      y,
      right,
      state,
      active,
      color,
      model: observedModel(name),
    }
  })

  const replayVisible = nodes.some(
    node => node.active && node.state === 'closed'
  )

  return (
    <div className="orbit-content">
      <div className="orbit-viewport">
        <svg
          viewBox="0 0 1000 280"
          className="orbit-svg"
          role="img"
          aria-label={
            'Gateway provider routing with circuit states and last successful route replay'
          }
        >
          <defs>
            <radialGradient
              id="orbit-silver"
              cx="35%"
              cy="28%"
              r="72%"
            >
              <stop offset="0" stopColor="#ffffff" />
              <stop offset=".32" stopColor="#cbd5e1" />
              <stop offset=".72" stopColor="#72849a" />
              <stop offset="1" stopColor="#334155" />
            </radialGradient>

            <radialGradient
              id="orbit-purple"
              cx="35%"
              cy="28%"
              r="72%"
            >
              <stop offset="0" stopColor="#f5f3ff" />
              <stop offset=".37" stopColor="#a5a5fc" />
              <stop offset="1" stopColor="#4c46c8" />
            </radialGradient>
          </defs>

          {/* Orbit guides */}
          <path
            className="orbit-guide"
            d="M500 12V228 M166 120H834"
          />

          <ellipse
            className="outer-orbit"
            cx="500"
            cy="156"
            rx="285"
            ry="112"
          />

          <path
            className="orbit-front"
            d="M230 120 A285 112 0 1 0 770 120"
          />

          {/* Redis cache orbit */}
          <ellipse
            className="cache-orbit"
            cx="500"
            cy="125"
            rx="96"
            ry="36"
          />

          {/* Provider connections */}
          {nodes.map(
            ({ name, x, y, state, active }) => {
              const path =
                `M500 120 Q${(500 + x) / 2} ${y - 43} ${x} ${y}`

              return (
                <g key={name}>
                  {/* Neutral connection line */}
                  <path
                    className={`connection ${state}`}
                    d={path}
                  />

                  {/* Only the pulse is purple */}
                  {active && state === 'closed' && (
                    <RoutePulse
                      key={last?.id}
                      path={path}
                    />
                  )}
                </g>
              )
            }
          )}

          {/* NexusLLM central node */}
          <circle
            className="planet"
            cx="500"
            cy="120"
            r="15"
            fill="url(#orbit-silver)"
          />

          <text
            className="orbit-name"
            x="500"
            y="97"
            textAnchor="middle"
          >
            NexusLLM
          </text>

          <text
            className="orbit-mono"
            x="500"
            y="178"
            textAnchor="middle"
          >
            Redis cache
          </text>

          {/* Provider nodes */}
          {nodes.map(
            ({
              name,
              x,
              y,
              right,
              state,
              active,
              color,
              model,
            }) => {
              const tx = right ? x + 30 : x - 32
              const anchor = right ? 'start' : 'end'

              return (
                <g key={name}>
                  <title>
                    {providerName(name)}: {states[state]}
                    {model
                      ? ` — Last observed model: ${model}`
                      : ''}
                  </title>

                  <circle
                    cx={x}
                    cy={y}
                    r={active ? 10 : 13}
                    className="planet"
                    fill={
                      active
                        ? 'url(#orbit-purple)'
                        : 'url(#orbit-silver)'
                    }
                    stroke={
                      state === 'closed' ? 'none' : color
                    }
                    strokeWidth={
                      state === 'closed' ? 0 : 2
                    }
                  />

                  <text
                    className="orbit-name"
                    x={tx}
                    y={y - 6}
                    textAnchor={anchor}
                  >
                    {providerName(name)}
                  </text>

                  <text
                    className="orbit-mono"
                    x={tx}
                    y={y + 10}
                    textAnchor={anchor}
                  >
                    {model ?? 'Model not reported'}
                  </text>

                  <text
                    className="orbit-mono"
                    x={tx}
                    y={y + 26}
                    textAnchor={anchor}
                    fill={color}
                  >
                    ● {states[state]}
                  </text>
                </g>
              )
            }
          )}
        </svg>
      </div>

      {/* Route and cache information */}
      <div className="orbit-footer mono">
        <span
          title="The pulse replays the last successful non-cached route. It does not represent an in-flight request."
        >
          {last
            ? `Last route${replayVisible ? ' (replay)' : ''}: NexusLLM → ${last.attempted_providers
                .map(providerName)
                .join(' → ')} (${last.model ?? 'model unknown'})`
            : 'Last route: No provider call observed in recent results'}
        </span>

        <span>
          CACHE RING: Redis · {cacheText}
        </span>
      </div>
    </div>
  )
}