import client from './client';
import type { Listing, ListingFilters, PaginatedListings } from '@/types';

export async function getListings(filters: ListingFilters = {}): Promise<PaginatedListings> {
  const params: Record<string, string | number | undefined> = {
    page: filters.page,
    page_size: filters.pageSize,
    min_price: filters.minPrice,
    max_price: filters.maxPrice,
    min_deal_score: filters.minDealScore,
    max_scam_probability: filters.maxScamProbability,
    condition: filters.condition,
    location: filters.location,
    search: filters.search,
    sort_by: filters.sortBy,
    sort_order: filters.sortOrder,
  };

  if (filters.marketplace?.length) {
    (params as Record<string, unknown>).marketplace = filters.marketplace.join(',');
  }

  // Remove undefined
  Object.keys(params).forEach((k) => params[k] === undefined && delete params[k]);

  const { data } = await client.get<PaginatedListings>('/api/v1/listings', { params });
  return data;
}

export async function getListing(id: number): Promise<Listing> {
  const { data } = await client.get<Listing>(`/api/v1/listings/${id}`);
  return data;
}
