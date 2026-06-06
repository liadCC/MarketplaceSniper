import client from './client';
import type { WatchlistItem } from '@/types';

export async function getWatchlist(): Promise<WatchlistItem[]> {
  const { data } = await client.get<WatchlistItem[]>('/api/v1/watchlist');
  return data;
}

export async function addToWatchlist(listing_id: number): Promise<WatchlistItem> {
  const { data } = await client.post<WatchlistItem>('/api/v1/watchlist', { listing_id });
  return data;
}

export async function removeFromWatchlist(id: number): Promise<void> {
  await client.delete(`/api/v1/watchlist/${id}`);
}
