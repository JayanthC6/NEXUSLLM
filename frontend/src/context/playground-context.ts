import { createContext, useContext, useState, useRef, useEffect } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { generateChat } from '../api/chat'
import { streamChat, type StreamProgress } from '../api/stream'
import type { ChatRequest, RequestIdentifiers } from '../types/chat'

// This hook is called by the provider above the page routes.
export function usePlaygroundState() {
  const queryClient = useQueryClient()

  const [provider, setProvider] = useState('auto')
  const [temperature, setTemperature] = useState(0.2)
  const [maxTokens, setMaxTokens] = useState('1024')
  const [useCache, setUseCache] = useState(false)
  const [prompt, setPrompt] = useState('')
  const [copyState, setCopyState] =
    useState<'idle' | 'copied' | 'failed'>('idle')

  const [streaming, setStreaming] = useState(false)
  const [progress, setProgress] = useState<StreamProgress | null>(null)
  const [identifiers, setIdentifiers] = useState<RequestIdentifiers>({})
  const [cancelled, setCancelled] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  // Keep the mutation observer alive while navigating between pages.
  const mutation = useMutation({
    mutationFn: async ({ request, stream }: { request: ChatRequest; stream: boolean }) => {
      if (!stream) return generateChat(request, setIdentifiers)
      const active = new AbortController()
      controller.current = active
      try {
        return await streamChat(request, active.signal, setProgress, setIdentifiers)
      } finally {
        controller.current = null
      }
    },
    retry: false,
    gcTime: 0,
    onSettled: () => {
      for (const key of [
        'overview',
        'recent-requests',
        'circuits',
        'live-metrics',
      ]) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
  })

  function run(request: ChatRequest) {
    setProgress(null)
    setIdentifiers({})
    setCancelled(false)
    mutation.mutate({ request, stream: streaming })
  }

  function stop() {
    if (!controller.current) return
    setCancelled(true)
    controller.current.abort()
  }

  function reset() {
    setProgress(null)
    setIdentifiers({})
    setCancelled(false)
    mutation.reset()
  }

  return {
    streaming, setStreaming, progress, identifiers, cancelled, run, stop, reset,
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
  }
}

export const PlaygroundContext = createContext<
  ReturnType<typeof usePlaygroundState> | null
>(null)

export function usePlayground() {
  const context = useContext(PlaygroundContext)

  if (!context) {
    throw new Error('PlaygroundProvider is required')
  }

  return context
}
