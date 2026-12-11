import { act, fireEvent, render, screen } from '@testing-library/react'
import { StrictMode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import App from '../App'
import { mockSockets, snapshot } from './fixtures'

it('shares one Strict Mode connection across station and manager routes', () => {
  vi.useFakeTimers()
  const { connect, sockets } = mockSockets()
  const view = render(
    <StrictMode>
      <MemoryRouter>
        <App openSocket={connect} />
      </MemoryRouter>
    </StrictMode>,
  )
  try {
    act(() => vi.advanceTimersByTime(0))
    expect(connect).toHaveBeenCalledOnce()
    expect(
      screen.getByRole('heading', { name: 'Select a station' }),
    ).toBeVisible()
    act(() => sockets[0].open())
    expect(screen.getByText('Synchronizing')).toBeVisible()
    act(() => sockets[0].publish(snapshot(2)))
    expect(screen.getByText('Live')).toBeVisible()
    fireEvent.click(screen.getByRole('link', { name: 'Bartender a' }))
    expect(screen.getByRole('heading', { name: 'Clocked out' })).toBeVisible()
    expect(
      screen.queryByRole('navigation', { name: 'Manager views' }),
    ).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: 'Select a station' }))
    fireEvent.click(screen.getByRole('link', { name: 'Live operations' }))
    expect(
      screen.getByRole('heading', { name: 'Live operations' }),
    ).toBeVisible()
    expect(
      screen.getByRole('navigation', { name: 'Manager views' }),
    ).toBeVisible()
    expect(screen.getByText('Live')).toBeVisible()
    expect(connect).toHaveBeenCalledOnce()
    act(() => sockets[0].disconnect())
    expect(screen.getByText(/Showing last known state/)).toBeVisible()
  } finally {
    view.unmount()
    act(() => vi.advanceTimersByTime(30_000))
    vi.useRealTimers()
  }
  expect(sockets[0].close).toHaveBeenCalledOnce()
  expect(connect).toHaveBeenCalledOnce()
})

it('offers station navigation for unknown routes and bartender identifiers', () => {
  vi.useFakeTimers()
  const { connect, sockets } = mockSockets()
  const missingRoute = render(
    <MemoryRouter initialEntries={['/missing']}>
      <App openSocket={connect} />
    </MemoryRouter>,
  )
  expect(
    screen.getByRole('heading', { name: 'Page unavailable' }),
  ).toBeVisible()
  missingRoute.unmount()
  const missingBartender = render(
    <MemoryRouter initialEntries={['/bartender/missing']}>
      <App openSocket={connect} />
    </MemoryRouter>,
  )
  try {
    act(() => vi.advanceTimersByTime(0))
    act(() => {
      sockets[0].open()
      sockets[0].publish(snapshot())
    })
    expect(
      screen.getByRole('heading', { name: 'Station unavailable' }),
    ).toBeVisible()
    expect(screen.getByRole('link', { name: 'Select a station' })).toBeVisible()
  } finally {
    missingBartender.unmount()
    vi.useRealTimers()
  }
})
