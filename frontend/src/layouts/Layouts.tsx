import { Link, NavLink, Outlet } from 'react-router-dom'
import {
  CommandFeedback,
  ConnectionStatus,
  StaleNotice,
} from '../components/OperationalFeedback'
import { useSnapshot } from '../operations/hooks'

function Layout({ manager = false }: { manager?: boolean }) {
  const session = useSnapshot()?.session_id
  return (
    <div className={manager ? 'layout layout--manager' : 'layout'}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <Link to="/" className="brand" aria-label="BarBuddy station selection">
          <span className="brand-mark" aria-hidden="true">
            B
          </span>
          BarBuddy
        </Link>
        {manager && (
          <nav className="manager-nav" aria-label="Manager views">
            <NavLink to="/manager" end>
              Live operations
            </NavLink>
            <NavLink to="/manager/performance">Performance</NavLink>
            <NavLink to="/benchmarks">Optimization lab</NavLink>
          </nav>
        )}
        <ConnectionStatus />
      </header>
      <main id="main" className="content" tabIndex={-1}>
        <StaleNotice />
        <CommandFeedback />
        <Outlet key={session} />
      </main>
    </div>
  )
}

export function StationLayout() {
  return <Layout />
}

export function ServiceLayout() {
  const session = useSnapshot()?.session_id
  return (
    <main className="service-layout">
      <StaleNotice />
      <CommandFeedback />
      <Outlet key={session} />
    </main>
  )
}

export function ManagerLayout() {
  return <Layout manager />
}
