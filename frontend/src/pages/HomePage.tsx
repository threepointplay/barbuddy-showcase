import { Link } from 'react-router-dom'
import { LoadingState } from '../components/OperationalFeedback'
import { StatusLabel } from '../components/primitives'
import { useSnapshot } from '../operations/hooks'

function HomePage() {
  const snapshot = useSnapshot()
  return (
    <div className="entry-content">
      <header className="entry-intro">
        <p className="eyebrow">BarBuddy</p>
        <h1>Select a station</h1>
        <p className="muted">Open a service display or the manager console.</p>
      </header>
      <section aria-labelledby="bartender-stations">
        <h2 id="bartender-stations">Bartender stations</h2>
        {snapshot ? (
          snapshot.bartenders.length ? (
            <div className="station-links">
              {snapshot.bartenders.map(({ id, display_name, clocked_in }) => (
                <Link
                  className="entry-link"
                  key={id}
                  to={`/bartender/${encodeURIComponent(id)}`}
                  aria-label={
                    display_name
                      ? `Bartender ${display_name}`
                      : `Bartender ${id}`
                  }
                >
                  <strong>{display_name ?? `Bartender ${id}`}</strong>
                  <div>
                    <StatusLabel tone={clocked_in ? 'positive' : 'neutral'}>
                      {clocked_in ? 'Clocked in' : 'Clocked out'}
                    </StatusLabel>
                  </div>
                </Link>
              ))}
            </div>
          ) : (
            <p>No bartender stations are configured.</p>
          )
        ) : (
          <LoadingState />
        )}
      </section>
      <nav className="entry-services" aria-label="Service and management">
        <Link to="/pickup" className="entry-link" aria-label="Pickup counter">
          <strong>Pickup counter</strong>
          <span className="muted">Ready tickets and staging zones</span>
        </Link>
        <Link to="/manager" className="entry-link" aria-label="Live operations">
          <strong>Manager console</strong>
          <span className="muted">Live operations and service performance</span>
        </Link>
        <Link
          to="/benchmarks"
          className="entry-link"
          aria-label="Optimization lab"
        >
          <strong>Optimization lab</strong>
          <span className="muted">
            Compare four policies on five simulated workloads
          </span>
        </Link>
      </nav>
    </div>
  )
}

export default HomePage
