import { test, after } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import Markdown from 'react-markdown'
import { createServer } from 'vite'
import { AxiosError } from 'axios'
import {
  readRequestIdentifiers, buildChatRequest, completionInfo, sdkBaseUrl, buildPythonExample,
} from '../src/utils/developer-tools.ts'

const traceId = '1'.repeat(32)
const requestId = '2'.repeat(32)
const headers = { 'x-nexus-trace-id': traceId, 'x-nexus-request-id': requestId }
const ids = { traceId, requestId }
const draft = buildChatRequest('Explain "Redis"\n😀', 'groq', 0.2, 128, true, false)

test('correlation headers are optional and only valid IDs are accepted', () => {
  assert.deepEqual(readRequestIdentifiers(name => headers[name]), ids)
  assert.deepEqual(readRequestIdentifiers(() => undefined), { traceId: undefined, requestId: undefined })
  assert.deepEqual(readRequestIdentifiers(name => name === 'x-nexus-trace-id' ? 'secret-not-an-id' : requestId),
    { traceId: undefined, requestId })
})

test('request example and live request share identical cache rules', () => {
  assert.equal(draft.use_cache, true)
  assert.equal(buildChatRequest('example', 'auto', 0.2, 128, true, false).use_cache, false)
  assert.equal(buildChatRequest('example', 'gemini', 0.2, 128, true, true).use_cache, false)
  assert.equal(buildChatRequest('example', 'gemini', 0.2, 128, false, false).use_cache, false)
})

test('finish reason is not inferred from HTTP success or token count', () => {
  assert.deepEqual(completionInfo('length'), { label: 'Token limit reached', warning: true })
  assert.deepEqual(completionInfo('stop'), { label: 'Finished', warning: false })
  assert.deepEqual(completionInfo(null), { label: 'Not reported', warning: false })
  assert.deepEqual(completionInfo(undefined), { label: 'Not reported', warning: false })
})

test('SDK URLs resolve correctly for packaged and standalone deployments', () => {
  assert.equal(sdkBaseUrl('/gateway', 'http://localhost:8181'), 'http://localhost:8181/gateway/v1')
  assert.equal(sdkBaseUrl('http://127.0.0.1:9000/', 'http://localhost:5173'), 'http://127.0.0.1:9000/v1')
  assert.equal(sdkBaseUrl('https://user:password@example.com/gateway?token=secret#fragment', 'https://example.com'),
    'https://example.com/gateway/v1')
})

test('SDK example uses the tenant alias, current parameters and runtime key prompt', () => {
  const code = buildPythonExample(draft, false, 'http://localhost:8181/gateway/v1')
  assert.ok(code.includes('model="nexus-groq"'))
  assert.ok(code.includes('max_completion_tokens=128'))
  assert.ok(code.includes('temperature=0.2'))
  assert.ok(code.includes(JSON.stringify(draft.prompt)))
  assert.ok(code.includes('api_key=getpass('))
  assert.ok(code.includes('max_retries=0'))
  assert.ok(code.includes('stream=False'))
  assert.ok(!code.includes('use_cache'))
  assert.ok(!code.includes('stream_options'))
})

test('SDK streaming example includes usage and guards empty choices', () => {
  const code = buildPythonExample({ ...draft, provider: 'auto' }, true, 'http://localhost:8181/gateway/v1')
  assert.ok(code.includes('model="nexus-auto"'))
  assert.ok(code.includes('stream=True'))
  assert.ok(code.includes('stream_options={"include_usage": True}'))
  assert.ok(code.includes('if chunk.choices:'))
  assert.ok(code.includes('if chunk.usage:'))
})

// Load actual TypeScript/React modules via the existing Vite dev dependency.
// No external calls, browser runtime, credentials or new packages are needed.
const vite = await createServer({ server: { middlewareMode: true, hmr: false, watch: null }, appType: 'custom' })
after(async () => { await vite.close() })

test('buffered success and HTTP rejection both report response correlation headers', async () => {
  const { api } = await vite.ssrLoadModule('/src/api/client.ts')
  const { generateChat } = await vite.ssrLoadModule('/src/api/chat.ts')
  const original = api.defaults.adapter
  try {
    const received = []
    api.defaults.adapter = async config => ({ data: { content: 'OK', finish_reason: 'length' }, status: 200, statusText: 'OK', headers, config })
    const result = await generateChat(draft, value => received.push(value))
    assert.deepEqual(received, [ids])
    assert.equal(result.response.finish_reason, 'length')
    api.defaults.adapter = async config => { throw new AxiosError('Rejected', 'ERR_BAD_REQUEST', config, undefined,
      { data: { detail: 'Rate limited' }, status: 429, statusText: 'Too Many Requests', headers, config }) }
    await assert.rejects(generateChat(draft, value => received.push(value)))
    assert.deepEqual(received, [ids, ids])
  } finally {
    api.defaults.adapter = original
  }
})

test('stream correlation arrives before body processing and retains actual finish reason', async () => {
  const { streamChat } = await vite.ssrLoadModule('/src/api/stream.ts')
  const originalFetch = globalThis.fetch
  const events = []
  const body = [
    { type: 'start', provider: 'groq', model: 'test', ttft_ms: 14 },
    { type: 'delta', text: 'Partial answer' },
    { type: 'done', response: { provider: 'groq', finish_reason: 'length' }, ttft_ms: 14 },
  ].map(event => 'data: ' + JSON.stringify(event) + '\n\n').join('')
  try {
    globalThis.fetch = async () => new Response(body, { headers: { ...headers, 'Content-Type': 'text/event-stream' } })
    const result = await streamChat(draft, new AbortController().signal,
      value => events.push(value), value => events.push(value))
    assert.deepEqual(events[0], ids)
    assert.equal(events.at(-1).text, 'Partial answer')
    assert.equal(result.response.finish_reason, 'length')
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Rate limited' }), { status: 429, headers })
    await assert.rejects(streamChat(draft, new AbortController().signal, () => assert.fail('unexpected text'), value => events.push(value)))
    assert.deepEqual(events.at(-1), ids)
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('Markdown fenced code receives a language label and copy button and stays inert', async () => {
  const { MarkdownCodeBlock } = await vite.ssrLoadModule('/src/components/playground/DeveloperTools.tsx')
  const html = renderToStaticMarkup(createElement(Markdown, {
    skipHtml: true,
    components: { pre: ({ children }) => createElement(MarkdownCodeBlock, null, children) },
    children: '\u0060\u0060\u0060python\nprint("<script>")\n\u0060\u0060\u0060',
  }))
  assert.ok(html.includes('Copy python code'))
  assert.ok(html.includes('&lt;script&gt;'))
  assert.ok(!html.includes('<script>'))
})

test('correlation panel shows actual IDs and clearly labels absent IDs', async () => {
  const { CorrelationDetails } = await vite.ssrLoadModule('/src/components/playground/DeveloperTools.tsx')
  const html = renderToStaticMarkup(createElement(CorrelationDetails, { identifiers: ids }))
  assert.ok(html.includes(traceId))
  assert.ok(html.includes(requestId))
  assert.ok(html.includes('not the database log record ID'))
  assert.ok(renderToStaticMarkup(createElement(CorrelationDetails, { identifiers: {} })).includes('may have no IDs'))
})

test('developer examples render from draft without including a key or sending a request', async () => {
  const { RequestExamples } = await vite.ssrLoadModule('/src/components/playground/DeveloperTools.tsx')
  const previous = globalThis.window
  globalThis.window = { location: { origin: 'http://localhost:8181' } }
  try {
    const html = renderToStaticMarkup(createElement(RequestExamples, { request: draft, streaming: false }))
    assert.ok(html.includes('Developer examples'))
    assert.ok(html.includes('Request JSON'))
    assert.ok(html.includes('Python SDK'))
    assert.ok(html.includes('&quot;provider&quot;: &quot;groq&quot;'))
    assert.ok(html.includes('examples are not sent automatically') || html.includes('Examples are not sent automatically'))
    assert.ok(!html.includes('Authorization'))
  } finally {
    if (previous === undefined) delete globalThis.window
    else globalThis.window = previous
  }
})
