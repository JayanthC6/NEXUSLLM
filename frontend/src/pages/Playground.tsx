import type { FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

import {
  AlertCircle,
  Check,
  ChevronDown,
  Copy,
  LoaderCircle,
  Terminal,
} from 'lucide-react'

import { gatewayApi } from '../api/gateway'
import { chatError } from '../api/chat'
import type { StreamProgress } from '../api/stream'
import { buildChatRequest, completionInfo } from '../utils/developer-tools'
import { CorrelationDetails, MarkdownCodeBlock, RequestExamples } from '../components/playground/DeveloperTools'
import { usePlayground } from '../context/playground-context'

import type {
  ChatRequest,
  ChatResult,
  RequestIdentifiers,
} from '../types/chat'

import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'

import {
  latency,
  number,
  providerName,
} from '../utils/formatters'

import './playground.css'

const MAX_TOKENS = 4096
const PROMPT_EXAMPLES = [
  { label: 'Explain a concept', prompt: 'Explain the circuit breaker design pattern in three short paragraphs.' },
  { label: 'Generate Python code', prompt: 'Write a Python binary search function and explain its time complexity.' },
  { label: 'Compare tools', prompt: 'Compare Redis and PostgreSQL in a concise Markdown table.' },
]

const displayTokens = (value: number | null) =>
  value == null ? '—' : number(value)

const names = (values: string[]) =>
  values.length
    ? values.map(providerName).join(', ')
    : 'None'

type Stage = {
  label: string
  tone: 'ok' | 'accent' | 'muted' | 'warning'
}

function RequestPath({
  result,
}: {
  result: ChatResult
}) {
  const { response, request } = result

  const stages: Stage[] = [
    {
      label: 'Request accepted',
      tone: 'ok',
    },
  ]

  if (response.cache_hit) {
    stages.push({
      label: 'Cache hit',
      tone: 'ok',
    })
  } else {
    stages.push({
      label:
        request.provider === 'auto'
          ? 'Auto routing: no cache hit'
          : !request.use_cache
            ? 'Cache not requested'
            : 'No cache hit',
      tone: 'muted',
    })

    for (const provider of response.attempted_providers) {
      stages.push({
        label: 'Attempted ' + providerName(provider),
        tone: 'accent',
      })
    }

    if (response.skipped_providers.length) {
      stages.push({
        label:
          'Skipped: ' + names(response.skipped_providers),
        tone: 'warning',
      })
    }

    if (response.retry_count > 0) {
      stages.push({
        label: 'Retries: ' + response.retry_count,
        tone: 'warning',
      })
    }

    if (response.fallback_used) {
      stages.push({
        label: 'Fallback used',
        tone: 'warning',
      })
    }
  }

  stages.push({
    label: 'Success: ' + providerName(response.provider),
    tone: 'ok',
  })

  return (
    <section
      className="panel playground-panel"
      aria-labelledby="path-title"
    >
      <div className="playground-panel-header">
        <h2 id="path-title">Request path</h2>

        <span className="mono playground-caption">
          {stages.length} stages
        </span>
      </div>

      <div className="request-path-grid">
        {stages.map((stage, index) => (
          <div
            className="request-stage mono"
            key={index}
          >
            <span
              className={
                'request-stage-dot ' + stage.tone
              }
              aria-hidden="true"
            />

            <span>{stage.label}</span>
          </div>
        ))}
      </div>

      <p className="playground-caption path-note">
        Summary from response metadata; not an
        event-by-event trace.
      </p>
    </section>
  )
}

function ResponseDetails({
  result, identifiers, progress,
}: {
  result?: ChatResult
  identifiers: RequestIdentifiers
  progress: StreamProgress | null
}) {
  const response = result?.response

  const rows = [
    [
      'Provider',
      response ? providerName(response.provider) : progress?.provider ? providerName(progress.provider) : '—',
    ],
    ['Model', response?.model ?? progress?.model ?? '—'],
    ['Finish reason', response ? completionInfo(response.finish_reason).label : '—'],
    [
      'Gateway latency',
      latency(response?.gateway_latency_ms),
    ],
    [
      'Time to first text',
      latency(response?.ttft_ms ?? progress?.ttftMs),
    ],
    [
      'Provider latency',
      latency(response?.latency_ms),
    ],
    [
      'Tokens',
      response
        ? displayTokens(response.total_tokens)
        : '—',
    ],
    [
      'Input tokens',
      response
        ? displayTokens(response.input_tokens)
        : '—',
    ],
    [
      'Output tokens',
      response
        ? displayTokens(response.output_tokens)
        : '—',
    ],
    [
      'Cache hit',
      response
        ? response.cache_hit
          ? 'Yes'
          : 'No'
        : '—',
    ],
    [
      'Fallback',
      response
        ? response.fallback_used
          ? 'Yes'
          : 'No'
        : '—',
    ],
    [
      'Retries',
      response
        ? number(response.retry_count)
        : '—',
    ],
    [
      'Attempted',
      response
        ? names(response.attempted_providers)
        : '—',
    ],
    [
      'Skipped',
      response
        ? names(response.skipped_providers)
        : '—',
    ],
  ]

  return (
    <section
      className="panel playground-panel details-panel"
      aria-labelledby="details-title"
    >
      <div className="playground-panel-header with-border">
        <h2 id="details-title">Response details</h2>
      </div>

      <dl className="response-details">
        {rows.map(([label, value]) => (
          <div
            className="response-detail-row"
            key={label}
          >
            <dt>{label}</dt>
            <dd className="mono">{value}</dd>
          </div>
        ))}
      </dl>

      <CorrelationDetails identifiers={identifiers} />

      {response?.cache_hit && (
        <p className="playground-caption details-note">
          Cached responses may not report tokens or
          provider calls.
        </p>
      )}
    </section>
  )
}

export default function Playground() {
  // Retrieve persistent in-memory state.
  const {
    provider,
    setProvider,
    temperature,
    setTemperature,
    maxTokens,
    setMaxTokens,
    useCache,
    setUseCache,
    prompt,
    setPrompt,
    copyState,
    setCopyState,
    mutation,
    streaming, setStreaming, progress, identifiers, cancelled, run, stop, reset,
  } = usePlayground()

  const providers = useQuery({
    queryKey: ['providers'],
    queryFn: ({ signal }) =>
      gatewayApi.providers(signal),
  })

  const info = useQuery({
    queryKey: ['gateway-info'],
    queryFn: ({ signal }) => gatewayApi.info(signal),
    staleTime: 60000,
  })
  const limits = info.data?.public_demo ? info.data.demo_limits : null
  const maxAllowedTokens = limits?.max_tokens ?? MAX_TOKENS
  const promptLength = Array.from(prompt).length
  const validPrompt = prompt.trim().length > 0 &&
    (!limits || promptLength <= limits.max_prompt_chars)

  const registered = providers.data?.providers ?? []

  const tokenCount = Number(maxTokens)

  const validTokens =
    Number.isInteger(tokenCount) &&
    tokenCount >= 1 &&
    tokenCount <= maxAllowedTokens

  const validProvider =
    registered.length > 0 &&
    (
      provider === 'auto' ||
      registered.includes(provider)
    )

  const canRun =
    !mutation.isPending &&
    !providers.isPending &&
    !providers.isError &&
    validProvider &&
    validTokens &&
    validPrompt

  const result = mutation.data
  const draftRequest: ChatRequest = buildChatRequest(prompt, provider, temperature, tokenCount, useCache, streaming)
  const finish = result ? completionInfo(result.response.finish_reason) : undefined

  const failure = mutation.isError && !cancelled
    ? chatError(mutation.error)
    : undefined

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!canRun) return

    setCopyState('idle')

    run(draftRequest)
  }

  function clear() {
    if (mutation.isPending) return

    setPrompt('')
    setCopyState('idle')
    reset()
  }

  async function copyResponse() {
    const text = result?.response.content ?? progress?.text
    if (!text) return

    try {
      await navigator.clipboard.writeText(
        text
      )

      setCopyState('copied')
    } catch {
      setCopyState('failed')
    }
  }

  return (
    <div className="playground-page">
      <header className="page-header">
        <div>
          <h1>LLM Playground</h1>
          <p>
            Test gateway routing, caching, and model
            parameters.
          </p>
        </div>

        <div className="desktop-theme">
          <ThemeSwitcher />
        </div>
      </header>

      <form
        className="playground-layout"
        onSubmit={submit}
      >
        {/* Request settings */}
        <section
          className="panel playground-panel settings-panel"
          aria-labelledby="settings-title"
        >
          <div className="playground-panel-header with-border">
            <h2 id="settings-title">
              Request settings
            </h2>
          </div>

          <fieldset
            className="request-settings"
            disabled={mutation.isPending}
          >
            <div className="playground-field">
              <label htmlFor="playground-provider">
                Provider
              </label>

              <div className="playground-select-wrap">
                <select
                  id="playground-provider"
                  value={provider}
                  onChange={event =>
                    setProvider(event.target.value)
                  }
                  disabled={
                    providers.isPending ||
                    providers.isError ||
                    !registered.length
                  }
                >
                  <option value="auto">
                    Auto routing
                  </option>

                  {provider !== 'auto' &&
                    !registered.includes(provider) && (
                      <option value={provider} disabled>
                        {providerName(provider)}{' '}
                        (unavailable)
                      </option>
                    )}

                  {registered.map(name => (
                    <option key={name} value={name}>
                      {providerName(name)}
                    </option>
                  ))}
                </select>

                <ChevronDown
                  size={15}
                  aria-hidden="true"
                />
              </div>

              {providers.isPending && (
                <p
                  className="playground-caption"
                  role="status"
                >
                  Loading providers…
                </p>
              )}

              {providers.isError && (
                <p
                  className="playground-error-text"
                  role="alert"
                >
                  Could not load providers.{' '}
                  <button
                    type="button"
                    className="text-link"
                    onClick={() => {
                      void providers.refetch()
                    }}
                  >
                    Retry
                  </button>
                </p>
              )}

              {!providers.isPending &&
                !providers.isError &&
                !registered.length && (
                  <p className="playground-caption">
                    No providers registered.
                  </p>
                )}
            </div>

            {/* Temperature */}
            <div className="playground-field">
              <div className="playground-label-row">
                <label htmlFor="playground-temperature">
                  Temperature
                </label>

                <output
                  htmlFor="playground-temperature"
                  className="mono"
                >
                  {temperature.toFixed(1)}
                </output>
              </div>

              <input
                id="playground-temperature"
                className="temperature-range"
                type="range"
                min={0}
                max={1}
                step={0.1}
                value={temperature}
                onChange={event =>
                  setTemperature(
                    Number(event.target.value)
                  )
                }
              />

              <div className="range-markers mono">
                <span>0.0</span>
                <span>0.5</span>
                <span>1.0</span>
              </div>
            </div>

            {/* Maximum tokens */}
            <div className="playground-field">
              <label htmlFor="playground-max-tokens">
                Maximum tokens
              </label>

              <input
                id="playground-max-tokens"
                className="playground-input mono"
                type="number"
                min={1}
                max={maxAllowedTokens}
                step={1}
                required
                value={maxTokens}
                aria-invalid={!validTokens}
                onChange={event =>
                  setMaxTokens(event.target.value)
                }
              />

              {!validTokens && (
                <p className="playground-error-text">
                  Enter an integer from 1 to{' '}
                  {maxAllowedTokens}.
                </p>
              )}
            </div>

            <div className="cache-setting">
              <div>
                <label htmlFor="playground-stream">Stream response</label>
                <p className="playground-caption">Display text as the provider generates it.</p>
              </div>
              <button id="playground-stream" type="button" role="switch"
                aria-checked={streaming} aria-label="Stream response"
                className={'cache-switch' + (streaming ? ' is-on' : '')}
                onClick={() => setStreaming(value => !value)}>
                <span />
              </button>
            </div>

            {/* Redis caching */}
            <div className="cache-setting">
              <div>
                <label htmlFor="playground-cache">
                  Enable caching
                </label>

                <p className="playground-caption">
                  {streaming ? 'Streaming bypasses Redis caching.' : provider === 'auto'
                    ? 'Choose a provider to use Redis caching.'
                    : 'Look up Redis cache first.'}
                </p>
              </div>

              <button
                id="playground-cache"
                type="button"
                role="switch"
                aria-checked={
                  !streaming && provider !== 'auto' && useCache
                }
                aria-label="Enable caching"
                className={
                  'cache-switch' +
                  (
                    !streaming && provider !== 'auto' && useCache
                      ? ' is-on'
                      : ''
                  )
                }
                disabled={streaming || provider === 'auto'}
                onClick={() =>
                  setUseCache(value => !value)
                }
              >
                <span />
              </button>
            </div>
          </fieldset>
        </section>

        <div className="playground-center">
          {/* Prompt */}
          <section
            className="panel playground-panel"
            aria-labelledby="prompt-title"
          >
            <div className="playground-panel-header">
              <h2 id="prompt-title">Prompt</h2>

              <span className="mono playground-caption">
                POST /api/v1/chat{streaming ? '/stream' : ''}
              </span>
            </div>

            {!prompt && (
              <div className="prompt-examples" aria-label="Example prompts">
                {PROMPT_EXAMPLES.map(example => (
                  <button type="button" className="button" key={example.label}
                    disabled={mutation.isPending} onClick={() => setPrompt(example.prompt)}>{example.label}</button>
                ))}
              </div>
            )}
            <textarea
              id="playground-prompt"
              aria-label="Prompt"
              placeholder="Enter your prompt here…"
              value={prompt}
              onChange={event =>
                setPrompt(event.target.value)
              }
              disabled={mutation.isPending}
              onKeyDown={event => {
                if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  if (canRun) event.currentTarget.form?.requestSubmit()
                }
              }}
              aria-describedby={limits ? "prompt-shortcut demo-prompt-limit" : "prompt-shortcut"}
              aria-invalid={!!limits && promptLength > limits.max_prompt_chars}
              rows={4}
              className="prompt-input"
              required
            />

            {limits && (
              <p id="demo-prompt-limit" className={promptLength > limits.max_prompt_chars ? 'playground-error-text' : 'playground-caption'}>
                {promptLength} / {limits.max_prompt_chars} characters · up to {limits.max_tokens} requested tokens.
                {' '}{limits.client_requests_per_minute} requests/minute per client, {limits.requests_per_minute} shared/minute.
              </p>
            )}
            <div className="playground-actions">
              <span id="prompt-shortcut" className="playground-caption shortcut-hint">
                Ctrl / ⌘ + Enter to run
              </span>
              <button
                className="button"
                type="button"
                disabled={
                  mutation.isPending ||
                  (!prompt && !result && !failure && !progress && !cancelled)
                }
                onClick={clear}
              >
                Clear
              </button>

              {mutation.isPending && streaming && (
                <button className="button" type="button" onClick={stop} disabled={cancelled}>
                  Stop generation
                </button>
              )}
              <button
                className="button playground-primary"
                type="submit"
                disabled={!canRun}
              >
                {mutation.isPending ? (
                  <>
                    <LoaderCircle
                      size={15}
                      className="animate-spin"
                    />
                    Generating…
                  </>
                ) : (
                  'Generate response'
                )}
              </button>
            </div>
          </section>

          {/* Response */}
          <section
            className="panel playground-panel"
            aria-labelledby="response-title"
          >
            <div className="playground-panel-header with-border">
              <div className="response-heading">
                <h2 id="response-title">Response</h2>

                {result && (
                  <span className="status-badge success mono">
                    <i className="status-dot" />
                    {result.status} OK
                  </span>
                )}
                {finish?.warning && <span className="status-badge warning">{finish.label}</span>}

                {failure?.status && (
                  <span className="status-badge error mono">
                    {failure.status}
                  </span>
                )}
              </div>

              <button
                type="button"
                className="button copy-button"
                disabled={!(result?.response.content || progress?.text)}
                onClick={() => {
                  void copyResponse()
                }}
              >
                {copyState === 'copied' ? (
                  <Check size={13} />
                ) : (
                  <Copy size={13} />
                )}

                {copyState === 'copied'
                  ? 'Copied'
                  : 'Copy'}
              </button>
            </div>

            {(progress || cancelled) && !result && (
              <div className="stream-summary" role="status">
                <span>{cancelled ? 'Stopped' : failure ? 'Interrupted' : progress?.provider ? 'Streaming' : 'Connecting'}</span>
                {progress?.provider && <span>{providerName(progress.provider)} · {progress.model}</span>}
                {progress?.ttftMs != null && <span>TTFT: {latency(progress.ttftMs)}</span>}
                {progress?.fallback && <span>Fallback</span>}
              </div>
            )}
            {mutation.isPending && !cancelled && !progress?.text ? (
              <div
                className="playground-response-state"
                role="status"
              >
                <LoaderCircle
                  className="text-accent animate-spin"
                  size={21}
                />

                <span>
                  Waiting for the gateway…
                </span>
              </div>
            ) : failure && !progress?.text ? (
              <div
                className="playground-response-error"
                role="alert"
              >
                <AlertCircle size={19} />

                <div>{failure.message}</div>
              </div>
            ) : result || progress?.text ? (
              <div
                className="response-content"
                aria-busy={mutation.isPending}
              >
                <Markdown
                  remarkPlugins={[remarkGfm]}
                  skipHtml
                  components={{
                    pre: ({ children }) => <MarkdownCodeBlock>{children}</MarkdownCodeBlock>,
                    a: ({ href, children }) => (
                      <a
                        href={href}
                        target={href?.startsWith('#') ? undefined : '_blank'}
                        rel="noopener noreferrer"
                      >
                        {children}
                      </a>
                    ),
                    img: ({ alt }) => (
                      <span className="response-image-placeholder">
                        [Image: {alt || 'External image omitted'}]
                      </span>
                    ),
                    table: ({ children }) => (
                      <div className="response-table-scroll">
                        <table>{children}</table>
                      </div>
                    ),
                  }}
                >
                  {result?.response.content || progress?.text || 'The gateway returned an empty response.'}
                </Markdown>
              </div>
            ) : cancelled ? (
              <div className="playground-response-state" role="status">Stopped before any response text arrived.</div>
            ) : (
              <div className="playground-response-state">
                <Terminal size={20} />

                <span>
                  Run a prompt to see the response here.
                </span>
              </div>
            )}

            {failure && progress?.text && (
              <p className="playground-error-text" role="alert">{failure.message} Partial output retained.</p>
            )}
            {cancelled && !result && <p className="playground-caption">Generation stopped. Any received text is incomplete.</p>}
            {finish?.warning && (
              <p className="inline-warning" role="status">The provider reached its token limit. This response may be incomplete. Ask for a shorter answer or increase maximum tokens within the allowed limit before running again.</p>
            )}
            {copyState === 'failed' && (
              <p
                className="playground-error-text"
                role="alert"
              >
                Clipboard unavailable. Select the
                response text and copy it manually.
              </p>
            )}
          </section>

          <RequestExamples request={draftRequest} streaming={streaming} />

          {/* Request path */}
          {result ? (
            <RequestPath result={result} />
          ) : (
            <section
              className="panel playground-panel"
              aria-labelledby="path-title"
            >
              <div className="playground-panel-header">
                <h2 id="path-title">
                  Request path
                </h2>
              </div>

              <p className="playground-caption">
                {failure
                  ? 'The failed response did not include routing metadata.'
                  : 'Routing details appear after a successful request.'}
              </p>
            </section>
          )}
        </div>

        <ResponseDetails result={result} identifiers={identifiers} progress={progress} />
      </form>
    </div>
  )
}
