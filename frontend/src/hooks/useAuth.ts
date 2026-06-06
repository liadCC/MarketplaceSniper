import { useAuthStore } from '@/store/auth';

export function useAuth() {
  const { user, accessToken, login, logout, setUser } = useAuthStore();

  return {
    user,
    accessToken,
    isAuthenticated: !!accessToken && !!user,
    login,
    logout,
    setUser,
  };
}
