import { createContext, useContext, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { generateChat } from '../api/chat'

export function usePlaygroundState() {
  const queryClient = useQueryClient()

  const [provider, setProvider] = useState('auto')
  const [temperature, setTemperature] = useState(0.2)
  const [maxTokens, setMaxTokens] = useState('1024')
  const [useCache, setUseCache] = useState(false)
  const [prompt, setPrompt] = useState('')

  const [copyState, setCopyState] =
    useState<'idle' | 'copied' | 'failed'>('idle')

  const mutation = useMutation({
    mutationFn: generateChat,
    retry: false,
    gcTime: 0,

    onSettled: () => {
      for (const key of [
        'overview',
        'recent-requests',
        'circuits',
        'live-metrics',
      ]) {
        void queryClient.invalidateQueries({
          queryKey: [key],
        })
      }
    },
  })

  return {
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