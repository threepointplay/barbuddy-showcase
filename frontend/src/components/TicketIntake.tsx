import { useState } from 'react'
import { useCatalog, useCommands } from '../operations/hooks'
import type { Snapshot } from '../api/contracts'
import { Button, Panel } from './primitives'

function blankLine() {
  return { id: crypto.randomUUID(), recipe: '', quantity: '1', modifiers: '' }
}

export function TicketIntake({
  snapshot,
  close,
}: {
  snapshot: Snapshot
  close: () => void
}) {
  const catalog = useCatalog()
  const commands = useCommands()
  const [id] = useState(() => crypto.randomUUID())
  const [lines, setLines] = useState(() => [blankLine()])
  const [error, setError] = useState('')
  const blocked = commands.blocked(`ticket:${id}`)
  const admitted = snapshot.tickets.some((ticket) => ticket.id === id)
  const capacity = snapshot.zones.reduce((sum, zone) => sum + zone.capacity, 0)

  function edit(
    index: number,
    field: 'recipe' | 'quantity' | 'modifiers',
    value: string,
  ) {
    setLines((current) =>
      current.map((line, i) =>
        i === index ? { ...line, [field]: value } : line,
      ),
    )
  }

  return (
    <Panel title="New demo ticket">
      {catalog?.error && <p role="alert">{catalog.error}</p>}
      {!catalog && <p className="muted">Waiting for the drink catalog.</p>}
      {catalog?.data?.length === 0 && (
        <p className="muted">No drinks configured.</p>
      )}
      {admitted ? (
        <div className="actions">
          <p role="status">Ticket received.</p>
          <Button onClick={close}>Close ticket form</Button>
        </div>
      ) : (
        <form
          className="order-form"
          onSubmit={async (event) => {
            event.preventDefault()
            if (blocked || !catalog?.data?.length) return
            const fields = new FormData(event.currentTarget)
            const drinks = lines.map((line) => ({
              definition_id: line.recipe,
              quantity: Number(line.quantity),
              modifiers: line.modifiers
                .split(',')
                .map((modifier) => modifier.trim())
                .filter(Boolean),
            }))
            const display = String(fields.get('display') ?? '').trim()
            if (!display) {
              setError('Enter a ticket display number.')
              return
            }
            if (
              drinks.reduce((sum, item) => sum + item.quantity, 0) > capacity
            ) {
              setError(
                `The staging counter has capacity for ${capacity} drinks per ticket.`,
              )
              return
            }
            setError('')
            const result = await commands.execute(
              {
                kind: 'submitTicket',
                body: {
                  id,
                  display_number: display,
                  server_id: String(fields.get('server') ?? '') || null,
                  pos_reference: String(fields.get('pos') ?? '').trim() || null,
                  drinks,
                },
              },
              snapshot.session_id,
            )
            if (result.status === 'blocked') setError(result.reason)
          }}
        >
          <fieldset disabled={blocked || !catalog?.data?.length}>
            <div className="form-row ticket-fields">
              <label>
                Ticket number
                <input
                  name="display"
                  required
                  maxLength={128}
                  placeholder="104"
                />
              </label>
              <label>
                Assigned server
                <select name="server" defaultValue="">
                  <option value="">Unassigned</option>
                  {Object.entries(snapshot.servers).map(([id, name]) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                POS reference <span className="muted">(optional)</span>
                <input name="pos" maxLength={128} />
              </label>
            </div>
            {lines.map((line, index) => (
              <div className="form-row drink-fields" key={line.id}>
                <label>
                  Drink {index + 1}
                  <select
                    required
                    value={line.recipe}
                    onChange={(event) =>
                      edit(index, 'recipe', event.target.value)
                    }
                  >
                    <option value="">Select a drink</option>
                    {catalog?.data?.map((drink) => (
                      <option key={drink.id} value={drink.id}>
                        {drink.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Quantity {index + 1}
                  <input
                    type="number"
                    min={1}
                    max={100}
                    step={1}
                    required
                    value={line.quantity}
                    onChange={(event) =>
                      edit(index, 'quantity', event.target.value)
                    }
                  />
                </label>
                <label>
                  Modifiers {index + 1}
                  <input
                    value={line.modifiers}
                    placeholder="no salt, no ice"
                    onChange={(event) =>
                      edit(index, 'modifiers', event.target.value)
                    }
                  />
                </label>
                {lines.length > 1 && (
                  <Button
                    className="button--secondary"
                    aria-label={`Remove drink line ${index + 1}`}
                    onClick={() =>
                      setLines((current) =>
                        current.filter(({ id }) => id !== line.id),
                      )
                    }
                  >
                    Remove
                  </Button>
                )}
              </div>
            ))}
            <div className="actions">
              <Button
                className="button--secondary"
                disabled={lines.length >= Math.min(capacity, 100)}
                onClick={() => setLines((current) => [...current, blankLine()])}
              >
                Add drink line
              </Button>
              <Button type="submit">Submit ticket</Button>
            </div>
          </fieldset>
          {error && (
            <p role="alert" className="notice notice--error">
              {error}
            </p>
          )}
          <Button className="button--secondary" onClick={close}>
            Close ticket form
          </Button>
        </form>
      )}
    </Panel>
  )
}
