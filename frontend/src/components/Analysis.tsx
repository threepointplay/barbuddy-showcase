import type { ReactNode } from 'react'

export function Metric({
  label,
  value,
  detail,
}: {
  label: string
  value: ReactNode
  detail?: ReactNode
}) {
  return (
    <div className="metric-card">
      <span className="metric-label">{label}</span>
      <strong className="metric">{value}</strong>
      {detail && <small className="muted">{detail}</small>}
    </div>
  )
}

export function Table({
  name,
  headings,
  children,
}: {
  name: string
  headings: string[]
  children: ReactNode
}) {
  return (
    <div className="table-scroll" role="region" aria-label={name} tabIndex={0}>
      <table aria-label={name}>
        <thead>
          <tr>
            {headings.map((heading) => (
              <th key={heading} scope="col">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
