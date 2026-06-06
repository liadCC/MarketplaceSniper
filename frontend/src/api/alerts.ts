import client from './client';
import type { Alert } from '@/types';

export async function getAlerts(): Promise<Alert[]> {
  const { data } = await client.get<Alert[]>('/api/v1/alerts');
  return data;
}

export async function markRead(id: number): Promise<void> {
  await client.put(`/api/v1/alerts/${id}/read`);
}
