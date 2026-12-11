import { useEffect, useEffectEvent, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ConnectionStatus,
  LoadingState,
} from '../components/OperationalFeedback'
import { Button } from '../components/primitives'
import {
  useCommands,
  useCurrentInstruction,
  useSnapshot,
} from '../operations/hooks'
import {
  instructionAction,
  instructionDrinks,
  zoneLabel,
} from '../operations/selectors'
import type { Snapshot } from '../api/contracts'

const doneCode = import.meta.env.VITE_BARBUDDY_DONE_KEY?.trim() || 'Space'
const interactive =
  'input, textarea, select, button, a, summary, [contenteditable], [role="button"], [role="textbox"]'

function useDoneShortcut(done: () => void) {
  const acknowledge = useEffectEvent(done)
  useEffect(() => {
    let held = false
    function down(event: KeyboardEvent) {
      if (event.code !== doneCode || held || event.repeat) return
      held = true
      if (
        event.defaultPrevented ||
        event.isComposing ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        (event.target instanceof Element && event.target.closest(interactive))
      )
        return
      event.preventDefault()
      acknowledge()
    }
    function up(event: KeyboardEvent) {
      if (event.code === doneCode) held = false
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  }, [])
}

export function InstructionDisplay({
  snapshot,
  instruction,
}: {
  snapshot: Snapshot
  instruction: Snapshot['instructions'][number]
}) {
  const groups = instructionDrinks(snapshot, instruction)
  const job = snapshot.equipment.jobs.find(
    ({ id }) => id === instruction.equipment_job_id,
  )
  return (
    <section
      className="instruction"
      aria-label="Current instruction"
      data-mixed={groups.length > 1}
    >
      {job && (
        <p className="instruction-action">
          {instructionAction(instruction)} <strong>{job.equipment_id}</strong>
        </p>
      )}
      {groups.map((group) => (
        <article className="drink-line" key={group.key}>
          <h2>
            <span className="drink-count">{group.quantity} ×</span> {group.name}
          </h2>
          {group.modifiers.length > 0 && (
            <p className="modifiers">{group.modifiers.join(' · ')}</p>
          )}
          {group.destinations.size > 0 && (
            <ul className="destinations">
              {[...group.destinations].map(([id, quantity]) => (
                <li key={id}>
                  <strong>{quantity}</strong> <span aria-hidden="true">→</span>{' '}
                  {zoneLabel(snapshot, id)}
                </li>
              ))}
            </ul>
          )}
        </article>
      ))}
    </section>
  )
}

export function ReconcileStarts({ bartenderId }: { bartenderId?: string }) {
  const snapshot = useSnapshot()
  const commands = useCommands()
  const [confirm, setConfirm] = useState<string>()
  if (!snapshot) return null
  const starts = snapshot.instructions.filter(
    (instruction) =>
      instruction.kind === 'START_EQUIPMENT' &&
      instruction.state === 'SKIPPED' &&
      (!bartenderId || instruction.bartender_id === bartenderId) &&
      snapshot.equipment.uncertain_job_ids.includes(
        instruction.equipment_job_id ?? '',
      ) &&
      !snapshot.reconciled_equipment_starts.some(
        ([id]) => id === instruction.id,
      ),
  )
  if (!starts.length) return null
  return (
    <details className="exception-controls">
      <summary>Equipment clearance required ({starts.length})</summary>
      <ul className="station-list">
        {starts.map((i) => {
          const job = snapshot.equipment.jobs.find(
            ({ id }) => id === i.equipment_job_id,
          )
          return (
            <li key={i.id}>
              <span>
                {job?.equipment_id} ·{' '}
                {instructionDrinks(snapshot, i)
                  .map((item) => item.name)
                  .join(', ')}
              </span>
              {confirm === i.id ? (
                <span className="actions">
                  <Button
                    type="button"
                    disabled={commands.blocked(`instruction:${i.id}`)}
                    onClick={() => {
                      setConfirm(undefined)
                      void commands.execute(
                        { kind: 'reconcileEquipment', instructionId: i.id },
                        snapshot.session_id,
                      )
                    }}
                  >
                    Confirm physically clear
                  </Button>
                  <Button
                    type="button"
                    className="button--secondary"
                    onClick={() => setConfirm(undefined)}
                  >
                    Cancel
                  </Button>
                </span>
              ) : (
                <Button
                  type="button"
                  className="button--secondary"
                  disabled={commands.blocked(`instruction:${i.id}`)}
                  onClick={() => setConfirm(i.id)}
                >
                  Reconcile skipped start
                </Button>
              )}
            </li>
          )
        })}
      </ul>
    </details>
  )
}

export default function BartenderPage() {
  const { id = '' } = useParams()
  const snapshot = useSnapshot()
  const bartender = snapshot?.bartenders.find((person) => person.id === id)
  const instruction = useCurrentInstruction(id)
  const commands = useCommands()
  const [skipTarget, setSkipTarget] = useState<string>()
  const blocked = commands.blocked(
    `bartender:${id}`,
    `instruction:${instruction?.id}`,
  )
  const resolve = (kind: 'done' | 'skip') => {
    if (!blocked && snapshot && instruction)
      void commands.execute(
        { kind, bartenderId: id, instructionId: instruction.id },
        snapshot.session_id,
      )
  }
  useDoneShortcut(() => {
    if (skipTarget !== instruction?.id) resolve('done')
  })

  if (!snapshot)
    return (
      <div className="operational-empty">
        <h1>Bartender station</h1>
        <LoadingState />
      </div>
    )
  if (!bartender)
    return (
      <div className="operational-empty">
        <h1>Station unavailable</h1>
        <Link to="/">Select a station</Link>
      </div>
    )

  const confirming = instruction && skipTarget === instruction.id
  return (
    <div className="workstation">
      {instruction ? (
        <InstructionDisplay snapshot={snapshot} instruction={instruction} />
      ) : (
        <div className="operational-empty">
          <h1>{bartender.clocked_in ? 'Waiting for work' : 'Clocked out'}</h1>
          {bartender.clocked_in ? (
            <p>New instructions appear here.</p>
          ) : (
            <Button
              disabled={blocked}
              onClick={() =>
                void commands.execute(
                  { kind: 'clockIn', bartenderId: id },
                  snapshot.session_id,
                )
              }
            >
              Clock in
            </Button>
          )}
        </div>
      )}
      <ReconcileStarts key={id} bartenderId={id} />
      <footer className="operation-footer">
        <div className="actions">
          <Link to="/" className="station-home" aria-label="Select a station">
            BarBuddy
          </Link>
          <strong>{bartender.display_name ?? bartender.id}</strong>
          <ConnectionStatus />
          <span className="muted">
            {
              snapshot.tickets.filter((ticket) => ticket.state !== 'READY')
                .length
            }{' '}
            outstanding
          </span>
        </div>
        {instruction && (
          <div className="actions" key={instruction.id}>
            {confirming ? (
              <>
                <Button
                  className="button--secondary"
                  disabled={blocked}
                  onClick={() => {
                    setSkipTarget(undefined)
                    resolve('skip')
                  }}
                >
                  Confirm skip
                </Button>
                <Button
                  className="button--secondary"
                  onClick={() => setSkipTarget(undefined)}
                >
                  Cancel
                </Button>
              </>
            ) : (
              <Button
                className="button--secondary"
                disabled={blocked}
                onClick={() => setSkipTarget(instruction.id)}
              >
                Skip
              </Button>
            )}
            <Button
              disabled={blocked || Boolean(confirming)}
              onClick={() => resolve('done')}
            >
              Done <kbd>{doneCode}</kbd>
            </Button>
          </div>
        )}
      </footer>
    </div>
  )
}
