export type Marketplace = 'facebook' | 'ebay' | 'mercari' | 'yahoo_auctions' | 'yad2';
export type Condition = 'new' | 'used' | 'any';

export interface SellerInfo {
  id: string;
  name: string;
  rating?: number;
  reviewCount?: number;
  joinedAt?: string;
  location?: string;
  verified?: boolean;
}

export interface Listing {
  id: number;
  externalId: string;
  marketplace: Marketplace;
  title: string;
  price: number;
  currency: string;
  fairPrice: number;
  estimatedSavings: number;
  dealScore: number;
  confidenceLevel: number;
  scamProbability: number;
  scamFlags: string[];
  images: string[];
  url: string;
  sellerInfo: SellerInfo;
  location: string;
  condition: string;
  description?: string;
  listedAt: string;
  scrapedAt: string;
  searchId?: number;
  isWatched?: boolean;
}

export interface ListingFilters {
  marketplace?: Marketplace[];
  minPrice?: number;
  maxPrice?: number;
  minDealScore?: number;
  maxScamProbability?: number;
  condition?: Condition;
  location?: string;
  search?: string;
  sortBy?: 'dealScore' | 'price' | 'listedAt' | 'estimatedSavings';
  sortOrder?: 'asc' | 'desc';
  page?: number;
  pageSize?: number;
}

export interface PaginatedListings {
  items: Listing[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}
