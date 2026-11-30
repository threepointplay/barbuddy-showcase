// BarBuddy v1.0.0-mvp excerpt. React type imports and stylesheet are omitted.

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
