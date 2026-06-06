export * from './listing';
export * from './search';
export * from './analytics';

export interface User {
  id: number;
  email: string;
  username: string;
  fullName?: string;
  avatarUrl?: string;
  createdAt: string;
  preferences: UserPreferences;
}

export interface UserPreferences {
  notificationsEnabled: boolean;
  emailNotifications: boolean;
  discordWebhook?: string;
  telegramChatId?: string;
  minDealScoreAlert: number;
  timezone: string;
  currency: string;
}

export interface AuthTokens {
  accessToken: string;
  refreshToken: string;
  expiresIn: number;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  email: string;
  username: string;
  password: string;
  fullName?: string;
}

export interface Alert {
  id: number;
  userId: number;
  listingId: number;
  searchId?: number;
  type: 'deal_found' | 'scam_detected' | 'price_drop' | 'new_listing';
  message: string;
  isRead: boolean;
  createdAt: string;
  listing?: import('./listing').Listing;
}

export interface WatchlistItem {
  id: number;
  userId: number;
  listingId: number;
  listing: import('./listing').Listing;
  addedAt: string;
  notes?: string;
}

export interface AIMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  reasoning?: string;
  listingContext?: number;
}

export interface APIError {
  message: string;
  code?: string;
  details?: Record<string, string[]>;
}
