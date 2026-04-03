// src/lib/auth.jsx
// React Context for authentication state.
// Wrap the whole app in <AuthProvider> so any component can call useAuth().

import { createContext, useContext, useState, useEffect } from 'react'
import api from './api'
import { setSentrySchoolContext, clearSentryContext } from './sentry'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser]     = useState(null)
  const [loading, setLoading] = useState(true)
  const [mustChangePassword, setMustChangePassword] = useState(false)

  const refreshPasswordStatus = async () => {
    try {
      const res = await api.get('/auth/password-status')
      const status = res?.data?.data
      const mustChange = !!status?.must_change_password
      setMustChangePassword(mustChange)
      localStorage.setItem('sp_must_change_password', mustChange ? '1' : '0')
      return status
    } catch (err) {
      setMustChangePassword(false)
      localStorage.setItem('sp_must_change_password', '0')
      return null
    }
  }

  // On app load, restore session from localStorage
  useEffect(() => {
    const stored = localStorage.getItem('sp_user')
    const token  = localStorage.getItem('sp_token')
    const hydrate = async () => {
      if (stored && token) {
        const parsed = JSON.parse(stored)
        setUser(parsed)
        setSentrySchoolContext(parsed.school_id, parsed.school_name, parsed.role)
        await refreshPasswordStatus()
      } else {
        setMustChangePassword(false)
      }
      setLoading(false)
    }
    hydrate()
  }, [])

  const login = async (email, password) => {
    const res = await api.post('/auth/login', { email, password })
    const { access_token, refresh_token, user: userData } = res.data.data
    localStorage.setItem('sp_token', access_token)
    // PRIORITY-0: Persist refresh token for silent renewal.
    if (refresh_token) localStorage.setItem('sp_refresh_token', refresh_token)
    localStorage.setItem('sp_user', JSON.stringify(userData))
    setUser(userData)
    setSentrySchoolContext(userData.school_id, userData.school_name, userData.role)
    const status = await refreshPasswordStatus()
    return { user: userData, passwordStatus: status }
  }

  const logout = () => {
    localStorage.removeItem('sp_token')
    localStorage.removeItem('sp_refresh_token')
    localStorage.removeItem('sp_user')
    localStorage.removeItem('sp_must_change_password')
    setUser(null)
    setMustChangePassword(false)
    clearSentryContext()
  }

  return (
    <AuthContext.Provider value={{ user, login, logout, loading, mustChangePassword, refreshPasswordStatus }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
