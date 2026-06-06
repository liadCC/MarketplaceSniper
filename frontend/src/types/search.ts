import type { Marketplace, Condition } from './listing';

export type CheckInterval = '5min' | '15min' | '30min' | '1hr';
export type NotificationChannel = 'discord' | 'telegram' | 'email';

export interface SavedSearch {
  id: number;
  userId: number;
  name: string;
  keywords: string[];
  marketplaces: Marketplace[];
  minPrice?: number;
  maxPrice?: number;
  location?: string;
  condition: Condition;
  checkInterval: CheckInterval;
  notificationChannels: NotificationChannel[];
  isActive: boolean;
  lastRunAt?: string;
  totalFound: number;
  createdAt: string;
  updatedAt: string;
}

export interface CreateSearchPayload {
  name: string;
  keywords: string[];
  marketplaces: Marketplace[];
  minPrice?: number;
  maxPrice?: number;
  location?: string;
  condition: Condition;
  checkInterval: CheckInterval;
  notificationChannels: NotificationChannel[];
}

export interface UpdateSearchPayload extends Partial<CreateSearchPayload> {
  isActive?: boolean;
}
