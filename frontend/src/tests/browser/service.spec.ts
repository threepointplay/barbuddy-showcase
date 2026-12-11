import { expect, test, type Page } from '@playwright/test'

test('navigates from station selection to pickup', async ({ page }) => {
  await page.goto('/')

  await expect(
    page.getByRole('heading', { name: 'Select a station' }),
  ).toBeVisible()
  await page.getByRole('link', { name: 'Pickup counter' }).click()
  await expect(
    page.getByRole('heading', { name: 'Pickup counter' }),
  ).toBeVisible()
})

async function enterTicket(
  manager: Page,
  number: string,
  recipe: string,
  quantity: string,
  modifiers = '',
) {
  await manager.getByRole('button', { name: 'Add ticket', exact: true }).click()
  await manager.getByLabel('Ticket number').fill(number)
  await manager.getByLabel('Assigned server').selectOption('alice')
  await manager
    .getByRole('combobox', { name: 'Drink 1', exact: true })
    .selectOption(recipe)
  await manager.getByLabel('Quantity 1').fill(quantity)
  await manager.getByLabel('Modifiers 1').fill(modifiers)
  await manager.getByRole('button', { name: 'Submit ticket' }).click()
  await expect(manager.getByText('Ticket received.')).toBeVisible()
  await manager.getByRole('button', { name: 'Close ticket form' }).click()
}

test('completes multi-zone and equipment tickets across three FastAPI clients', async ({
  page: manager,
  browser,
  baseURL,
}, testInfo) => {
  test.skip(
    process.env.BARBUDDY_BROWSER_LIVE !== '1',
    'Requires the local FastAPI backend.',
  )
  test.setTimeout(100_000)
  manager.setDefaultTimeout(10_000)
  const sockets: string[] = []
  manager.on('websocket', (socket) => {
    if (new URL(socket.url()).pathname === '/api/v1/ws')
      sockets.push(socket.url())
  })

  const bartenderContext = await browser.newContext({
    baseURL,
    viewport: { width: 1440, height: 900 },
  })
  const pickupContext = await browser.newContext({
    baseURL,
    hasTouch: true,
    viewport: { width: 1440, height: 900 },
  })
  const bartender = await bartenderContext.newPage()
  const pickup = await pickupContext.newPage()
  try {
    await manager.setViewportSize({ width: 1440, height: 1050 })
    await Promise.all([
      manager.goto('/'),
      bartender.goto('/bartender/a'),
      pickup.goto('/pickup'),
    ])
    await expect(
      manager.getByRole('link', { name: 'Bartender Alex' }),
    ).toBeVisible()
    await manager.screenshot({
      path: testInfo.outputPath('01-station-selection.png'),
    })
    await manager.getByRole('link', { name: 'Live operations' }).click()
    await manager.getByRole('button', { name: 'Clock in Alex' }).click()
    await expect(
      bartender.getByRole('heading', { name: 'Waiting for work' }),
    ).toBeVisible()

    await enterTicket(manager, '104', 'margarita', '4', 'no salt')
    const active = manager
      .getByRole('table', { name: 'Active tickets' })
      .getByRole('row', { name: /#104/ })
    await expect(active).toContainText('Alice')
    await expect(active).toContainText('0 / 4')
    await expect(
      bartender.getByRole('heading', { name: /4 × Margarita/i }),
    ).toBeVisible()
    await expect(bartender.getByText('no salt', { exact: false })).toBeVisible()
    await expect(
      bartender.getByRole('region', { name: 'Current instruction' }),
    ).toContainText('Zone 2')
    await bartender.screenshot({
      path: testInfo.outputPath('02-bartender.png'),
    })
    await bartender.keyboard.press('Space')
    await expect(active).toContainText('4 / 4')
    const readyZones = pickup.getByRole('button', {
      name: /^Zone [12].*#104.*READY/i,
    })
    await expect(readyZones).toHaveCount(2)
    await pickup.screenshot({ path: testInfo.outputPath('03-pickup.png') })
    await manager.screenshot({
      path: testInfo.outputPath('04-live-operations.png'),
      fullPage: true,
    })
    const chosenZone = readyZones.first()
    await chosenZone.tap()
    await expect(chosenZone).toContainText('Tap again')
    await chosenZone.tap()
    await expect(readyZones).toHaveCount(0)
    await expect(
      pickup.getByRole('button', { name: /^Zone [12].*AVAILABLE/i }),
    ).toHaveCount(2)
    await manager.getByText('Collected tickets (1)').click()
    await expect(
      manager
        .getByRole('table', { name: 'Collected tickets' })
        .getByRole('row', { name: /#104/ }),
    ).toContainText('Collected')

    await enterTicket(manager, '105', 'pina-colada', '1')
    const instruction = bartender.getByRole('region', {
      name: 'Current instruction',
    })
    await expect(instruction).toContainText(/Start\s+blender/i)
    await bartender.getByRole('button', { name: /Done/ }).click()
    await expect(
      manager.getByText(/Processing · Estimated milestone/),
    ).toBeVisible()
    await expect(instruction).toContainText(/Retrieve and stage\s+blender/i, {
      timeout: 55_000,
    })
    await expect(manager.getByText('Retrieval in progress')).toBeVisible()
    await bartender.getByRole('button', { name: /Done/ }).click()
    const equipmentReady = pickup.getByRole('button', {
      name: /^Zone .*#105.*READY/i,
    })
    await expect(equipmentReady).toBeEnabled()
    await equipmentReady.focus()
    await pickup.keyboard.press('Enter')
    await expect(equipmentReady).toContainText('Tap again')
    await pickup.keyboard.press('Enter')
    await expect(equipmentReady).toHaveCount(0)
    await expect(manager.getByText('Collected tickets (2)')).toBeVisible()
    await expect(manager.getByText('1 / 1 slots available')).toBeVisible()

    await manager.getByRole('link', { name: 'Performance' }).click()
    await expect(
      manager.getByRole('row', { name: /READY to confirmed pickup/ }),
    ).toContainText('2 / 2')
    const chart = manager.getByRole('img', {
      name: 'Predicted wait cost improvement by planning pass',
    })
    await expect(chart.getByTitle(/Pass \d+ · 0%/).first()).toBeVisible()
    await manager.getByText('Latest planning decision').click()
    await expect(manager.getByText('Issued work source').first()).toBeVisible()
    await manager.screenshot({
      path: testInfo.outputPath('05-performance.png'),
      fullPage: true,
    })
    await manager.getByRole('link', { name: 'Optimization lab' }).click()
    await expect(
      manager.getByRole('table', { name: 'Policy outcomes' }),
    ).toBeVisible()
    await manager.screenshot({
      path: testInfo.outputPath('06-optimization-lab.png'),
      fullPage: true,
    })
    expect(sockets).toHaveLength(1)

    await manager.getByRole('link', { name: 'Live operations' }).click()
    await manager.getByText('Demo configuration').click()
    await manager.getByRole('button', { name: 'Reset demo' }).click()
    await manager.getByRole('button', { name: 'Clear demo session' }).click()
    await expect(
      bartender.getByRole('heading', { name: 'Clocked out' }),
    ).toBeVisible()
    await expect(manager.getByText('Collected tickets (2)')).toHaveCount(0)
    await expect(
      manager.getByText(
        'No planning decision has been recorded in this session.',
      ),
    ).toBeVisible()
  } finally {
    await Promise.all([bartenderContext.close(), pickupContext.close()])
  }
})
