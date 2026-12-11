import type { ComponentProps, ReactNode } from 'react'

export function Button({
  className,
  type = 'button',
  ...props
}: ComponentProps<'button'>) {
  return (
    <button {...props} type={type} className={`button ${className ?? ''}`} />
  )
}

export function Panel({
  children,
  title,
}: {
  children: ReactNode
  title: string
}) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {children}
    </section>
  )
}

export function StatusLabel({
  children,
  tone = 'neutral',
}: {
  children: ReactNode
  tone?: 'neutral' | 'positive' | 'warning' | 'critical'
}) {
  return <span className={`status status--${tone}`}>{children}</span>
}
