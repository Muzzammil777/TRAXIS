import type { ReactNode } from 'react'

export function PageHeading({ title, children }: { title: string; children?: ReactNode }) {
  return <header className="page-heading workspace-heading">
    <h1>{title}</h1>
    {children && <div className="heading-actions">{children}</div>}
  </header>
}
