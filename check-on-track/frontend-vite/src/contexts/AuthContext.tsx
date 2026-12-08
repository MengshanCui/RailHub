// src/contexts/AuthContext.tsx
import { createContext, useContext, ReactNode, useState, useCallback } from 'react';

type AuthContextType = {
  token: string | null;
  setAuthToken: (token: string | null) => void;
  username: string | null;
  setUsername: (username: string | null) => void;
};

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(
    localStorage.getItem('token')
  );

  
  const [username, setUsername] = useState<string | null>(
    localStorage.getItem('username')
  );


  const setAuthToken = useCallback((newToken: string | null) => {
    if (newToken) {
      localStorage.setItem('token', newToken);
    } else {
      localStorage.removeItem('token');
    }
    setToken(newToken);
  }, []);

  return (
    <AuthContext.Provider value={{ 
      token, setAuthToken,
      username, setUsername
      }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};