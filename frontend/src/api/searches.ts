import client from './client';
import type { SavedSearch, CreateSearchPayload } from '@/types';

export async function getSearches(): Promise<SavedSearch[]> {
  const { data } = await client.get<SavedSearch[]>('/api/v1/searches');
  return data;
}

export async function createSearch(payload: CreateSearchPayload): Promise<SavedSearch> {
  const body = {
    name: payload.name,
    raw_query: payload.keywords.join(' '),
    marketplaces: payload.marketplaces,
    max_price: payload.maxPrice,
    deal_score_threshold: 50,
    scam_max_threshold: 0.3,
    notify_channels: payload.notificationChannels,
    interval_seconds: intervalToSeconds(payload.checkInterval),
  };
  const { data } = await client.post<SavedSearch>('/api/v1/searches', body);
  return data;
}

export async function deleteSearch(id: number): Promise<void> {
  await client.delete(`/api/v1/searches/${id}`);
}

function intervalToSeconds(interval: string): number {
  switch (interval) {
    case '5min': return 300;
    case '15min': return 900;
    case '30min': return 1800;
    case '1hr': return 3600;
    default: return 900;
  }
}
