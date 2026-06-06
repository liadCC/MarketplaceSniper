import client from './client';
import type { User, AuthTokens, LoginPayload, RegisterPayload } from '@/types';

interface AuthResponse {
  accessToken: string;
  refreshToken: string;
  tokenType: string;
}

export async function login(payload: LoginPayload): Promise<AuthResponse> {
  const { data } = await client.post<AuthResponse>('/api/v1/auth/login', payload);
  return data;
}

export async function register(payload: RegisterPayload): Promise<AuthResponse> {
  const { data } = await client.post<AuthResponse>('/api/v1/auth/register', payload);
  return data;
}

export async function getMe(): Promise<User> {
  const { data } = await client.get<User>('/api/v1/auth/me');
  return data;
}

export async function refresh(refreshToken: string): Promise<{ accessToken: string }> {
  const { data } = await client.post<{ accessToken: string }>('/api/v1/auth/refresh', {
    refreshToken,
  });
  return data;
}

export function toAuthTokens(response: AuthResponse): AuthTokens {
  return {
    accessToken: response.accessToken,
    refreshToken: response.refreshToken,
    expiresIn: 3600,
  };
}
