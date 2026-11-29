import { createContext, useContext } from 'react'
import type { Me } from './api.ts'

// The signed-in person, available to every page (main currency, admin or not) without passing it down.
export const MeContext = createContext<Me>({ username: '', is_admin: false, totp_enabled: false, main_currency: 'USD' })
export const useMe = () => useContext(MeContext)
