import { Link, Route, Routes } from 'react-router-dom'
import { StationLayout, ManagerLayout, ServiceLayout } from './layouts/Layouts'
import { OperationsProvider } from './operations/OperationsProvider'
import type { ComponentProps } from 'react'
import HomePage from './pages/HomePage'
import BartenderPage from './pages/BartenderPage'
import PickupPage from './pages/PickupPage'
import ManagerPage from './pages/ManagerPage'
import PerformancePage from './pages/PerformancePage'
import BenchmarksPage from './pages/BenchmarksPage'

function App({
  api,
  openSocket,
}: Omit<ComponentProps<typeof OperationsProvider>, 'children'>) {
  return (
    <OperationsProvider api={api} openSocket={openSocket}>
      <Routes>
        <Route element={<StationLayout />}>
          <Route index element={<HomePage />} />
          <Route
            path="*"
            element={
              <>
                <h1>Page unavailable</h1>
                <Link to="/">Return to station selection</Link>
              </>
            }
          />
        </Route>
        <Route element={<ServiceLayout />}>
          <Route path="bartender/:id" element={<BartenderPage />} />
          <Route path="pickup" element={<PickupPage />} />
        </Route>
        <Route element={<ManagerLayout />}>
          <Route path="manager" element={<ManagerPage />} />
          <Route path="manager/performance" element={<PerformancePage />} />
          <Route path="benchmarks" element={<BenchmarksPage />} />
        </Route>
      </Routes>
    </OperationsProvider>
  )
}

export default App
