// BarBuddy v1.0.0-mvp excerpt. Imports, test harness, and fixture implementations are omitted.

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
