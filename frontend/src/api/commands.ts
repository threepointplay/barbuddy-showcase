import type {
  TicketIntake,
  TransferAcceptance,
  TransferRequest,
  WriteBody,
  WriteParams,
  WritePath,
} from './contracts'

export type Command =
  | { kind: 'submitTicket'; body: TicketIntake }
  | { kind: 'clockIn' | 'clockOut'; bartenderId: string }
  | { kind: 'done' | 'skip'; bartenderId: string; instructionId: string }
  | { kind: 'collect'; ticketId: string }
  | { kind: 'reserveZone'; zoneId: string; ticketId: string }
  | { kind: 'requestTransfer'; ticketId: string; body: TransferRequest }
  | {
      kind: 'acceptTransfer'
      ticketId: string
      transferId: string
      body: TransferAcceptance
    }
  | { kind: 'reconcileEquipment'; instructionId: string }
  | { kind: 'reset' }

export interface CommandIdentity {
  readonly key: string
  readonly sessionId: string
  readonly kind: Command['kind']
  readonly path: string
  readonly body?: string
  readonly resources: readonly string[]
}

export function fillPath(path: string, params: Record<string, string>): string {
  return path.replace(/\{(\w+)\}/g, (_, name: string) => {
    const value = params[name]
    // The backend uses this identifier pattern. Reject dot segments before URL normalization.
    if (!value || !/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(value)) {
      throw new TypeError(`Invalid ${name}`)
    }
    return encodeURIComponent(value)
  })
}

export function createCommand(
  sessionId: string,
  command: Command,
): CommandIdentity {
  // The random key and backend resource identity keep retries idempotent.
  const key = crypto.randomUUID()
  function build<P extends WritePath>(
    path: P,
    params: WriteParams<P>,
    resources: string[],
    ...[body]: WriteBody<NoInfer<P>>
  ): CommandIdentity {
    return Object.freeze({
      key,
      sessionId,
      kind: command.kind,
      path: fillPath(path, params),
      resources: Object.freeze(resources),
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  }
  switch (command.kind) {
    case 'submitTicket':
      return build(
        '/api/v1/tickets',
        {},
        [`ticket:${command.body.id}`],
        command.body,
      )
    case 'clockIn':
    case 'clockOut':
      return build(
        command.kind === 'clockIn'
          ? '/api/v1/bartenders/{bartender_id}/clock-in'
          : '/api/v1/bartenders/{bartender_id}/clock-out',
        { bartender_id: command.bartenderId },
        [`bartender:${command.bartenderId}`],
      )
    case 'done':
    case 'skip':
      return build(
        command.kind === 'done'
          ? '/api/v1/bartenders/{bartender_id}/instructions/{instruction_id}/done'
          : '/api/v1/bartenders/{bartender_id}/instructions/{instruction_id}/skip',
        {
          bartender_id: command.bartenderId,
          instruction_id: command.instructionId,
        },
        [
          `bartender:${command.bartenderId}`,
          `instruction:${command.instructionId}`,
        ],
      )
    case 'collect':
      return build(
        '/api/v1/tickets/{ticket_id}/collect',
        { ticket_id: command.ticketId },
        [`ticket:${command.ticketId}`],
      )
    case 'reserveZone':
      return build(
        '/api/v1/zones/{zone_id}/reserve/{ticket_id}',
        { zone_id: command.zoneId, ticket_id: command.ticketId },
        [`zone:${command.zoneId}`, `ticket:${command.ticketId}`],
      )
    case 'requestTransfer':
      return build(
        '/api/v1/tickets/{ticket_id}/server-transfers',
        { ticket_id: command.ticketId },
        [`ticket:${command.ticketId}`],
        command.body,
      )
    case 'acceptTransfer':
      return build(
        '/api/v1/tickets/{ticket_id}/server-transfers/{transfer_id}/accept',
        { ticket_id: command.ticketId, transfer_id: command.transferId },
        [`ticket:${command.ticketId}`],
        command.body,
      )
    case 'reconcileEquipment':
      return build(
        '/api/v1/equipment/skipped-starts/{instruction_id}/reconcile',
        { instruction_id: command.instructionId },
        [`instruction:${command.instructionId}`],
      )
    case 'reset':
      return build('/api/v1/demo/reset', {}, ['*'])
  }
}
