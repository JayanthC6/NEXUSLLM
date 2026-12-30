import { AlertCircle, LoaderCircle, Inbox } from 'lucide-react'
import { describeError } from '../../api/client'

export function LoadingState({ label = 'Loading data…' }: { label?: string }) {
  return <div className="panel-state" role="status"><LoaderCircle size={22} className="animate-spin text-accent" /><span>{label}</span></div>
}

export function EmptyState({ label }: { label: string }) {
  return <div className="panel-state"><Inbox size={23} /><span>{label}</span></div>
}

export function ErrorState({ error, retry }: { error: unknown; retry: () => void }) {
  return <div className="panel-state error-state" role="alert"><AlertCircle size={22} /><span>{describeError(error)}</span><button className="button" onClick={retry}>Try again</button></div>
}
