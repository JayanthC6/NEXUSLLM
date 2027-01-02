import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readStream, StreamError } from '../src/api/stream-reader.ts'

const request = { prompt: 'test', provider: 'gemini', max_tokens: 128, temperature: 0.2, use_cache: false }
const start = { type: 'start', provider: 'gemini', model: 'mock', ttft_ms: 12, fallback_used: false }
const complete = { type: 'done', response: { provider: 'gemini', model: 'mock', total_tokens: 5 }, ttft_ms: 12 }
const frame = event => 'data: ' + JSON.stringify(event) + '\r\n\r\n'

function response(events) {
  const bytes = new TextEncoder().encode(events.map(frame).join(''))
  // Deliberately fragment every byte, even multi-byte Unicode and CRLF.
  let index = 0
  return new Response(new ReadableStream({
    pull(controller) {
      if (index === bytes.length) controller.close()
      else controller.enqueue(bytes.slice(index, ++index))
    },
  }), { headers: { 'Content-Type': 'text/event-stream' } })
}

test('fragmented SSE updates text before final metadata', async () => {
  const updates = []
  const result = await readStream(response([start, { type: 'delta', text: 'Hello ' }, { type: 'delta', text: '世界' }, complete]), request, p => updates.push(p))
  assert.deepEqual(updates.map(p => p.text), ['', 'Hello ', 'Hello 世界'])
  assert.equal(result.response.content, 'Hello 世界')
  assert.equal(result.response.ttft_ms, 12)
})

test('EOF without terminal frame is failure, retains partial progress', async () => {
  const updates = []
  await assert.rejects(readStream(response([start, { type: 'delta', text: 'partial' }]), request, p => updates.push(p)), /ended before completion/)
  assert.equal(updates.at(-1).text, 'partial')
})

test('in-band provider error retains status and partial progress', async () => {
  const updates = []
  await assert.rejects(readStream(response([start, { type: 'delta', text: 'partial' }, { type: 'error', status: 504, message: 'Timed out' }]), request, p => updates.push(p)),
    error => error instanceof StreamError && error.status === 504)
  assert.equal(updates.at(-1).text, 'partial')
})

test('quota rejection is an HTTP failure, not a stream', async () => {
  const failure = new Response(JSON.stringify({ detail: { message: 'Rate limit exceeded' } }), { status: 429, headers: { 'Retry-After': '30' } })
  await assert.rejects(readStream(failure, request, () => assert.fail('unexpected progress')),
    error => error instanceof StreamError && error.status === 429 && error.message.includes('30'))
})

test('non-SSE response and events after completion are rejected', async () => {
  await assert.rejects(readStream(new Response('not SSE'), request, () => {}), /Expected a streaming/)
  await assert.rejects(readStream(response([start, complete, { type: 'delta', text: 'late' }]), request, () => {}), /after stream completion/)
})
