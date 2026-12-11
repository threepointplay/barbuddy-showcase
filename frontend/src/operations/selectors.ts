import type { Snapshot } from '../api/contracts'

export function selectCurrentInstruction(
  snapshot: Snapshot | null,
  bartenderId: string,
) {
  const bartender = snapshot?.bartenders.find(({ id }) => id === bartenderId)
  return (
    snapshot?.instructions.find(
      (instruction) =>
        instruction.id === bartender?.active_instruction_id &&
        instruction.bartender_id === bartenderId &&
        instruction.state === 'STARTED',
    ) ?? null
  )
}

export function selectTicket(snapshot: Snapshot | null, ticketId: string) {
  return snapshot?.tickets.find(({ id }) => id === ticketId) ?? null
}

export function selectPickupTickets(snapshot: Snapshot | null) {
  if (!snapshot) return []
  const ready = new Set(snapshot.ready_for_pickup_ticket_ids)
  return snapshot.tickets.filter(({ id }) => ready.has(id))
}

type Instruction = Snapshot['instructions'][number]

export function orderedZones(snapshot: Snapshot) {
  const byId = new Map(snapshot.zones.map((zone) => [zone.id, zone]))
  return snapshot.zone_order.flatMap((id) => byId.get(id) ?? [])
}

export function zoneLabel(snapshot: Snapshot, id: string) {
  const position = snapshot.zone_order.indexOf(id)
  return position === -1 ? id : `Zone ${position + 1}`
}

export function instructionDrinks(
  snapshot: Snapshot,
  instruction: Instruction,
) {
  const drinks = new Map(
    snapshot.tickets.flatMap((ticket) =>
      ticket.drinks.map((drink) => [drink.id, drink] as const),
    ),
  )
  const destinations = new Map(instruction.staging_destinations)
  const groups = new Map<
    string,
    {
      key: string
      name: string
      modifiers: string[]
      quantity: number
      destinations: Map<string, number>
    }
  >()
  for (const id of instruction.drink_ids) {
    const drink = drinks.get(id)
    const recipe = drink?.definition_id ?? id
    const modifiers = [...(drink?.modifiers ?? [])].sort()
    const key = JSON.stringify([recipe, modifiers])
    const group = groups.get(key) ?? {
      key,
      name: snapshot.recipe_names[recipe] ?? recipe,
      modifiers,
      quantity: 0,
      destinations: new Map<string, number>(),
    }
    group.quantity += 1
    const zone = destinations.get(id)
    if (zone)
      group.destinations.set(zone, (group.destinations.get(zone) ?? 0) + 1)
    groups.set(key, group)
  }
  return [...groups.values()]
}

export function instructionAction(instruction: Instruction) {
  if (instruction.kind === 'START_EQUIPMENT') return 'Start'
  if (instruction.kind === 'RETRIEVE_AND_STAGE') return 'Retrieve and stage'
  return 'Prepare and stage'
}
