import runtime from './runtime-schema.json'
import type { components, paths } from './schema'

export type Snapshot = components['schemas']['SnapshotView']
export type WebSocketMessage = Snapshot
export type BackendError = components['schemas']['ErrorDetail']
export type TicketIntake = components['schemas']['TicketIntake']
export type TransferRequest = components['schemas']['TransferRequest']
export type TransferAcceptance = components['schemas']['TransferAcceptance']
export type Metrics = components['schemas']['OperationalMetrics']
export type Diagnostics = components['schemas']['OptimizerStatus']

export type ReadPath = {
  [P in keyof paths]: paths[P]['get'] extends undefined ? never : P
}[keyof paths]
export type WritePath = {
  [P in keyof paths]: paths[P]['post'] extends undefined ? never : P
}[keyof paths]
type JsonSuccess<T> = T extends {
  responses: { 200: { content: { 'application/json': infer Body } } }
}
  ? Body
  : never
export type ReadResponse<P extends ReadPath> = JsonSuccess<paths[P]['get']>

type PathParams<T> = T extends { parameters: { path: infer Params } }
  ? Params
  : Record<string, never>
export type ReadParams<P extends ReadPath> = PathParams<paths[P]['get']>
export type WriteParams<P extends WritePath> = PathParams<paths[P]['post']>
type JsonBody<T> = T extends {
  requestBody: { content: { 'application/json': infer Body } }
}
  ? [body: Body]
  : []
export type WriteBody<P extends WritePath> = JsonBody<paths[P]['post']>

interface Schema {
  $ref?: string
  type?: string
  properties?: Record<string, Schema>
  required?: string[]
  additionalProperties?: boolean | Schema
  items?: Schema
  prefixItems?: Schema[]
  minItems?: number
  maxItems?: number
  minLength?: number
  maxLength?: number
  minimum?: number
  maximum?: number
  exclusiveMinimum?: number
  exclusiveMaximum?: number
  pattern?: string
  format?: string
  enum?: unknown[]
  const?: unknown
  anyOf?: Schema[]
}

const schemas: Record<string, Schema> = runtime.components
const responses: Record<string, Schema> = runtime.responses

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function matches(value: unknown, schema: Schema): boolean {
  if (schema.$ref) {
    const target = schemas[schema.$ref.slice('#/components/schemas/'.length)]
    if (!target || !matches(value, target)) return false
  }
  if (schema.anyOf && !schema.anyOf.some((choice) => matches(value, choice)))
    return false
  if (schema.enum && !schema.enum.includes(value)) return false
  if ('const' in schema && value !== schema.const) return false

  switch (schema.type) {
    case 'object':
      return (
        isRecord(value) &&
        (schema.required ?? []).every((key) => Object.hasOwn(value, key)) &&
        Object.entries(value).every(([key, field]) => {
          const property =
            schema.properties && Object.hasOwn(schema.properties, key)
              ? schema.properties[key]
              : schema.additionalProperties
          return typeof property === 'object'
            ? matches(field, property)
            : property !== false
        })
      )
    case 'array':
      return (
        Array.isArray(value) &&
        value.length >= (schema.minItems ?? 0) &&
        value.length <= (schema.maxItems ?? Infinity) &&
        value.every((item: unknown, index) => {
          const constraint = schema.prefixItems?.[index] ?? schema.items
          return !constraint || matches(item, constraint)
        })
      )
    case 'integer':
    case 'number':
      return (
        typeof value === 'number' &&
        Number.isFinite(value) &&
        (schema.type !== 'integer' || Number.isSafeInteger(value)) &&
        value >= (schema.minimum ?? -Infinity) &&
        value <= (schema.maximum ?? Infinity) &&
        value > (schema.exclusiveMinimum ?? -Infinity) &&
        value < (schema.exclusiveMaximum ?? Infinity)
      )
    case 'string':
      return (
        typeof value === 'string' &&
        value.length >= (schema.minLength ?? 0) &&
        value.length <= (schema.maxLength ?? Infinity) &&
        (!schema.pattern || new RegExp(schema.pattern, 'u').test(value)) &&
        (schema.format !== 'date-time' ||
          (/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(
            value,
          ) &&
            Number.isFinite(Date.parse(value)))) &&
        (schema.format !== 'duration' ||
          /^-?P(?=\d|T\d)(?:\d+D)?(?:T(?=\d)(?:\d+H)?(?:\d+M)?(?:\d+(?:\.\d+)?S)?)?$/.test(
            value,
          ))
      )
    case 'boolean':
      return typeof value === 'boolean'
    case 'null':
      return value === null
    default:
      return schema.type === undefined
  }
}

export function isSnapshot(value: unknown): value is Snapshot {
  return matches(value, schemas.SnapshotView)
}

export function isReadResponse<P extends ReadPath>(
  path: P,
  value: unknown,
): value is ReadResponse<P> {
  const schema = responses[`get ${path}`]
  return Boolean(schema && matches(value, schema))
}

export function isErrorResponse(
  value: unknown,
): value is { error: BackendError } {
  return matches(value, schemas.ErrorResponse)
}

export function parseSocketMessage(data: unknown): WebSocketMessage | null {
  if (typeof data !== 'string') return null
  try {
    const message: unknown = JSON.parse(data)
    return isSnapshot(message) ? message : null
  } catch {
    return null
  }
}
