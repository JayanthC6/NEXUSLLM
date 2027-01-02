import { NavLink } from 'react-router-dom'
import { Orbit, BookOpen, X } from 'lucide-react'
import { navigation } from './navigation'
import { API_DOCS_URL } from '../../api/client'


interface Props {
  open: boolean
  onClose: () => void
  version?: string
  health?: string
}

export function Sidebar({ open, onClose, version, health }: Props) {
  return (
    <>
      {open && <button className="mobile-overlay" aria-label="Close navigation" onClick={onClose} />}
      <aside id="main-sidebar" className={`sidebar ${open ? 'is-open' : ''}`}>
        <div className="brand">
          <Orbit size={20} className="text-accent shrink-0" aria-hidden="true" />
          <span className="brand-name">NexusLLM</span>
          {version && <span className="brand-version mono">v{version}</span>}
          <button className="mobile-close icon-button" aria-label="Close navigation" onClick={onClose}><X size={18} /></button>
        </div>
        <nav aria-label="Main navigation" className="navigation">
          {navigation.map(({ to, label, Icon }) => (
            <NavLink key={to} to={to} end={to === '/'} onClick={onClose}
              className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
              <Icon size={16} aria-hidden="true" /><span>{label}</span>
            </NavLink>
          ))}
          <a className="nav-item" href={API_DOCS_URL} target="_blank" rel="noopener noreferrer">
            <BookOpen size={16} aria-hidden="true" /><span>API Documentation</span>
          </a>
        </nav>
        <div className="sidebar-footer mono" title="Application liveness only; not provider health">
          Gateway{version ? ` / v${version}` : ''}
          <span className="footer-status"><i className={`status-dot ${health === 'healthy' ? 'ok' : health === 'unreachable' ? 'bad' : 'muted'}`} />{health === 'healthy' ? 'Reachable' : health === 'unreachable' ? 'Unreachable' : 'Checking'}</span>
        </div>
      </aside>
    </>
  )
}
