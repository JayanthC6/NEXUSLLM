import type { ChatRequest, ChatResponse, RequestIdentifiers } from '../types/chat.ts'

/** Correlation IDs are optional: the gateway may not have emitted headers. */
export function readRequestIdentifiers(getHeader: (name: string) => unknown): RequestIdentifiers {
  function id(name: string) {
    const value = getHeader(name)
    return typeof value === 'string' && /^[a-f0-9]{32}$/i.test(value) ? value : undefined
  }
  return {
    traceId: id('x-nexus-trace-id'),
    requestId: id('x-nexus-request-id'),
  }
}

export function buildChatRequest(
  prompt: string, provider: string, temperature: number,
  maxTokens: number, useCache: boolean, streaming: boolean,
): ChatRequest {
  return {
    prompt, provider, temperature, max_tokens: maxTokens,
    use_cache: !streaming && provider !== 'auto' && useCache,
  }
}

/** A transport-level 200 is not evidence that all requested text was generated. */
export function completionInfo(reason: ChatResponse['finish_reason']) {
  if (reason === 'length') return { label: 'Token limit reached', warning: true }
  if (reason === 'stop') return { label: 'Finished', warning: false }
  return { label: 'Not reported', warning: false }
}

export function sdkBaseUrl(apiBase: string, origin: string): string {
  const url = new URL(apiBase || '/', origin)
  url.pathname = url.pathname.replace(/\/+$/, '') + '/v1'
  // Never include URL credentials, query strings or fragments in copied examples.
  url.username = ''
  url.password = ''
  url.search = ''
  url.hash = ''
  return url.toString()
}

export function buildPythonExample(request: ChatRequest, streaming: boolean, baseUrl: string): string {
  const alias = ['gemini', 'groq'].includes(request.provider) ? 'nexus-' + request.provider : 'nexus-auto'
  // JSON string literals are also valid Python string literals for this text.
  const prompt = JSON.stringify(request.prompt.trim() ? request.prompt : 'Explain binary search.')
  const lines = [
    'from getpass import getpass',
    'from openai import OpenAI',
    '',
    'with OpenAI(',
    '    base_url=' + JSON.stringify(baseUrl) + ',',
    '    api_key=getpass("NexusLLM tenant API key: "),',
    '    max_retries=0,',
    '    timeout=75,',
    ') as client:',
    '    response = client.chat.completions.create(',
    '        model=' + JSON.stringify(alias) + ',',
    '        messages=[{"role": "user", "content": ' + prompt + '}],',
    '        temperature=' + request.temperature + ',',
    '        max_completion_tokens=' + request.max_tokens + ',',
    '        stream=' + (streaming ? 'True' : 'False') + ',',
    ...(streaming ? ['        stream_options={"include_usage": True},'] : []),
    '    )',
    ...(streaming ? [
      '    for chunk in response:',
      '        if chunk.choices:',
      '            choice = chunk.choices[0]',
      '            print(choice.delta.content or "", end="", flush=True)',
      '            if choice.finish_reason:',
      '                print("\\nFinish reason:", choice.finish_reason)',
      '        if chunk.usage:',
      '            print("\\nUsage:", chunk.usage)',
    ] : [
      '    print(response.choices[0].message.content or "")',
      '    print("Finish reason:", response.choices[0].finish_reason)',
      '    print("Usage:", response.usage)',
    ]),
  ]
  return lines.join('\n')
}
