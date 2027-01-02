import { isValidElement, useState, type ReactNode } from 'react'
import { Check, Copy, Code2 } from 'lucide-react'
import type { ChatRequest, RequestIdentifiers } from '../../types/chat'
import { API_BASE_URL } from '../../api/client'
import { buildPythonExample, sdkBaseUrl } from '../../utils/developer-tools'

function CopyText({ text, label }: { text: string; label: string }) {
  const [feedback, setFeedback] = useState<{ text: string; success: boolean } | null>(null)
  const current = feedback?.text === text ? feedback : null
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setFeedback({ text, success: true })
    } catch {
      setFeedback({ text, success: false })
    }
  }
  return (
    <div className="developer-copy">
      <button type="button" className="button copy-button" onClick={() => void copy()}
        disabled={!text} aria-label={label}>
        {current?.success ? <Check size={13} /> : <Copy size={13} />}
        {current?.success ? 'Copied' : 'Copy'}
      </button>
      {current && <span role="status" className={current.success ? 'sr-only' : 'playground-error-text'}>
        {current.success ? 'Copied to clipboard' : 'Clipboard unavailable; select the text manually.'}
      </span>}
    </div>
  )
}

export function CodeSample({ language, text }: { language: string; text: string }) {
  return (
    <div className="developer-code">
      <div className="developer-code-toolbar">
        <span className="mono">{language}</span>
        <CopyText text={text} label={'Copy ' + language + ' code'} />
      </div>
      <pre tabIndex={0} aria-label={language + ' code'}><code>{text}</code></pre>
    </div>
  )
}

/** Markdown code blocks remain inert text, including incomplete streamed fences. */
export function MarkdownCodeBlock({ children }: { children?: ReactNode }) {
  if (isValidElement<{ className?: string; children?: ReactNode }>(children)
    && typeof children.props.children === 'string') {
    const language = children.props.className?.match(/(?:^|\s)language-([\w+.-]+)/)?.[1] || 'Text'
    return <CodeSample language={language} text={children.props.children.replace(/\n$/, '')} />
  }
  return <pre tabIndex={0}>{children}</pre>
}

export function CorrelationDetails({ identifiers }: { identifiers: RequestIdentifiers }) {
  const { traceId, requestId } = identifiers
  return (
    <section className="correlation-details" aria-label="Request correlation">
      <h3>Request correlation</h3>
      {!traceId && !requestId ? (
        <p className="playground-caption">IDs appear when the gateway returns correlation headers. A request stopped before headers arrive may have no IDs here.</p>
      ) : (
        <>
          {([['Trace ID', traceId], ['Correlation request ID', requestId]] as const).map(([label, value]) =>
            value && <div className="correlation-item" key={label}>
              <div className="correlation-label"><span>{label}</span><CopyText text={value} label={'Copy ' + label} /></div>
              <code className="mono">{value}</code>
            </div>
          )}
          <p className="playground-caption">Use these IDs to find structured gateway logs. With Tempo configured, paste the trace ID into Grafana Explore. The correlation ID is not the database log record ID.</p>
        </>
      )}
    </section>
  )
}

export function RequestExamples({ request, streaming }: { request: ChatRequest; streaming: boolean }) {
  const [kind, setKind] = useState<'json' | 'python'>('json')
  const valid = Number.isInteger(request.max_tokens) && request.max_tokens >= 1 && request.max_tokens <= 4096
  const endpoint = API_BASE_URL + '/api/v1/chat' + (streaming ? '/stream' : '')
  const baseUrl = sdkBaseUrl(API_BASE_URL, window.location.origin)
  return (
    <details className="panel playground-panel request-examples">
      <summary><Code2 size={16} aria-hidden="true" /> <span>Developer examples</span></summary>
      <p className="playground-caption">Generated from the current draft settings. Examples are not sent automatically.</p>
      <div className="example-chooser" role="group" aria-label="Example format">
        <button type="button" className="button" aria-pressed={kind === 'json'} onClick={() => setKind('json')}>Request JSON</button>
        <button type="button" className="button" aria-pressed={kind === 'python'} onClick={() => setKind('python')}>Python SDK</button>
      </div>
      {!valid ? <p className="playground-error-text" role="status">Enter valid maximum tokens to generate an example.</p> : kind === 'json' ? (
        <>
          <p className="playground-caption example-endpoint mono">POST {endpoint}</p>
          <CodeSample language="JSON" text={JSON.stringify(request, null, 2)} />
          <p className="playground-caption">Console endpoints use console authentication in a protected deployment.</p>
        </>
      ) : (
        <>
          <p className="playground-caption">Install the OpenAI Python SDK with <code>python -m pip install openai</code>. Issue a NexusLLM tenant key in API Keys; the example prompts for it privately. The compatibility API does not use response caching and accepts at most 20,000 characters of message content.</p>
          {request.prompt.length > 20000 ? <p className="playground-error-text">Shorten the prompt to use this SDK example.</p> :
            <CodeSample language="Python" text={buildPythonExample(request, streaming, baseUrl)} />}
        </>
      )}
    </details>
  )
}
