import type { Marketplace } from './listing';

export interface DashboardStats {
  dealsFoundToday: number;
  avgDealScore: number;
  estimatedMoneySaved: number;
  activeSearches: number;
  totalListingsScanned: number;
  scamAlertsToday: number;
}

export interface PriceTrendPoint {
  date: string;
  avgPrice: number;
  minPrice: number;
  maxPrice: number;
  listingCount: number;
}

export interface DealScoreDistribution {
  range: string;
  count: number;
  label: string;
}

export interface MarketplaceBreakdown {
  marketplace: Marketplace;
  count: number;
  avgDealScore: number;
  percentage: number;
}

export interface AnalyticsData {
  priceTrends: PriceTrendPoint[];
  dealScoreDistribution: DealScoreDistribution[];
  marketplaceBreakdown: MarketplaceBreakdown[];
  topDeals: TopDeal[];
  scamStats: ScamStats;
}

export interface TopDeal {
  id: number;
  title: string;
  price: number;
  fairPrice: number;
  dealScore: number;
  estimatedSavings: number;
  marketplace: Marketplace;
  url: string;
}

export interface ScamStats {
  totalScanned: number;
  flaggedCount: number;
  flaggedPercentage: number;
  topFlags: { flag: string; count: number }[];
}
