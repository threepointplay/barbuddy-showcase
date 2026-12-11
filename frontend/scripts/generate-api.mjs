import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import openapiTS, { astToString } from 'openapi-typescript'
import prettier from 'prettier'

const source = process.argv[2] ?? 'http://127.0.0.1:8000/openapi.json'
const schema = source.startsWith('http:')
  ? await fetch(source, { signal: AbortSignal.timeout(5000) }).then(
      (response) => {
        if (!response.ok)
          throw new Error(
            `OpenAPI download failed with HTTP ${response.status}`,
          )
        return response.json()
      },
    )
  : JSON.parse(await readFile(source, 'utf8'))

const write = async (name, contents) => {
  const path = fileURLToPath(new URL(`../src/api/${name}`, import.meta.url))
  const options = await prettier.resolveConfig(path)
  await writeFile(
    path,
    await prettier.format(contents, { ...options, filepath: path }),
  )
}

const responses = {}
for (const [path, operations] of Object.entries(schema.paths)) {
  for (const [method, operation] of Object.entries(operations)) {
    const success = Object.entries(operation.responses).find(([status]) =>
      /^2\d\d$/.test(status),
    )
    if (!success)
      throw new Error(`Missing success response for ${method} ${path}`)
    responses[`${method} ${path}`] =
      success[1].content['application/json'].schema
  }
}

// Successful FastAPI responses serialize defaults and nulls. ErrorResponse is
// serialized separately and omits missing issues. Request defaults stay optional.
const outputSchemas = new Set()
function requireOutputFields(node) {
  if (outputSchemas.has(node)) return
  outputSchemas.add(node)
  if (node.$ref)
    requireOutputFields(schema.components.schemas[node.$ref.split('/').at(-1)])
  if (node.properties) node.required = Object.keys(node.properties)
  for (const child of children(node)) requireOutputFields(child)
}
Object.values(responses).forEach(requireOutputFields)
for (const name of [
  'SnapshotView',
  'CurrentInstruction',
  'OperationalMetrics',
  'OptimizerStatus',
]) {
  schema.components.schemas[name].properties.revision.minimum = 0
  schema.components.schemas[name].properties.session_id.minLength = 1
}

const runtime = { components: schema.components.schemas, responses }
const supported = new Set([
  '$ref',
  'type',
  'properties',
  'required',
  'additionalProperties',
  'items',
  'prefixItems',
  'minItems',
  'maxItems',
  'minLength',
  'maxLength',
  'minimum',
  'maximum',
  'exclusiveMinimum',
  'exclusiveMaximum',
  'pattern',
  'format',
  'enum',
  'const',
  'anyOf',
  'default',
  'title',
  'description',
])
function children(node) {
  return [
    ...Object.values(node.properties ?? {}),
    ...(node.anyOf ?? []),
    ...(node.prefixItems ?? []),
    node.items,
    node.additionalProperties,
  ].filter((child) => child && typeof child === 'object')
}
function checkSchema(node) {
  for (const key of Object.keys(node)) {
    if (!supported.has(key))
      throw new Error(`Unsupported validation keyword: ${key}`)
  }
  if (node.format && !['date-time', 'duration'].includes(node.format)) {
    throw new Error(`Unsupported validation format: ${node.format}`)
  }
  if (
    node.type &&
    ![
      'object',
      'array',
      'integer',
      'number',
      'string',
      'boolean',
      'null',
    ].includes(node.type)
  ) {
    throw new Error(`Unsupported validation type: ${node.type}`)
  }
  if (node.$ref && !/^#\/components\/schemas\/\w+$/.test(node.$ref)) {
    throw new Error(`Unsupported validation reference: ${node.$ref}`)
  }
  children(node).forEach(checkSchema)
}
Object.values(runtime.components).forEach(checkSchema)
Object.values(responses).forEach(checkSchema)

await write(
  'schema.d.ts',
  astToString(await openapiTS(schema, { defaultNonNullable: false })),
)
await write('runtime-schema.json', JSON.stringify(runtime))
