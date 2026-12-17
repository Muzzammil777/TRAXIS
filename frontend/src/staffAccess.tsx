import { createContext } from 'react'

export const StaffAccess = createContext<{ token: string; roles: string[] } | null>(null)
