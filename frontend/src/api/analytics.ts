import client from './client';
import type {
  DashboardStats,
  MarketplaceBreakdown,
  DealScoreDistribution,
} from '@/types';

interface OverviewResponse {
  total_listings: number;
  active_searches: number;
  avg_deal_score: number;
  avg_scam_probability: number;
  deals_found_today: number;
  savings_today: number;
}

export async function getOverview(): Promise<OverviewResponse> {
  const { data } = await client.get<OverviewResponse>('/api/v1/analytics/overview');
  return data;
}

export async function getPriceTrends(
  product_id: string
): Promise<{ date: string; price: number; fair_price: number }[]> {
  const { data } = await client.get(`/api/v1/analytics/price_trends/${product_id}`);
  return data;
}

export async function getMarketplaceBreakdown(): Promise<MarketplaceBreakdown[]> {
  const { data } = await client.get<MarketplaceBreakdown[]>(
    '/api/v1/analytics/marketplace_breakdown'
  );
  return data;
}

export async function getDealScoreDistribution(): Promise<DealScoreDistribution[]> {
  const { data } = await client.get<DealScoreDistribution[]>(
    '/api/v1/analytics/deal_score_distribution'
  );
  return data;
}

// Map overview response to DashboardStats shape
export function mapOverviewToStats(overview: OverviewResponse): DashboardStats {
  return {
    dealsFoundToday: overview.deals_found_today,
    avgDealScore: overview.avg_deal_score,
    estimatedMoneySaved: overview.savings_today,
    activeSearches: overview.active_searches,
    totalListingsScanned: overview.total_listings,
    scamAlertsToday: 0,
  };
}
