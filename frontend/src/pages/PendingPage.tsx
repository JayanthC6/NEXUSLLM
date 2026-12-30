import { Link } from 'react-router-dom'
import { ThemeSwitcher } from '../components/layout/ThemeSwitcher'

export function PendingPage({ title }: { title: string }) {
  return (
    <>
      <header className="page-header">
        <div><h1>{title}</h1></div>
        <div className="desktop-theme"><ThemeSwitcher /></div>
      </header>
      <div className="panel panel-state pending-page">
        <span>This page is planned for the next frontend phase.</span>
        <Link className="button" to="/">Back to Overview</Link>
      </div>
    </>
  )
}
