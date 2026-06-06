import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { getListings } from '@/api/listings';
import type { ListingFilters } from '@/types';
import { ListingCard } from '@/components/listings/ListingCard';
import { ListingFiltersPanel } from '@/components/listings/ListingFiltersPanel';
import { Spinner } from '@/components/ui/Spinner';
import { Button } from '@/components/ui/Button';
import { Link } from 'react-router-dom';

export default function Listings() {
  const [filters, setFilters] = useState<ListingFilters>({
    sortBy: 'dealScore',
    sortOrder: 'desc',
    pageSize: 20,
    page: 1,
  });

  const { data, isLoading } = useQuery({
    queryKey: ['listings', filters],
    queryFn: () => getListings(filters),
    placeholderData: (prev) => prev,
  });

  const handleApply = (newFilters: ListingFilters) => {
    setFilters({ ...newFilters, page: 1, pageSize: 20 });
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-bold text-white">Listings</h1>
        <p className="text-sm text-zinc-400 mt-0.5">
          {data ? `${data.total.toLocaleString()} listings found` : 'Browse all deals'}
        </p>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[280px_1fr] gap-6">
        {/* Filters */}
        <div className="xl:sticky xl:top-20 xl:self-start">
          <ListingFiltersPanel defaultValues={filters} onApply={handleApply} />
        </div>

        {/* Grid */}
        <div className="space-y-4">
          {isLoading ? (
            <div className="flex justify-center py-12"><Spinner /></div>
          ) : data?.items.length ? (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {data.items.map((listing) => (
                  <Link key={listing.id} to={`/listings/${listing.id}`} className="block">
                    <ListingCard listing={listing} />
                  </Link>
                ))}
              </div>

              {/* Pagination */}
              <div className="flex items-center justify-between pt-2">
                <p className="text-sm text-zinc-500">
                  Page {data.page} of {data.totalPages}
                </p>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={data.page <= 1}
                    onClick={() => setFilters((f) => ({ ...f, page: (f.page ?? 1) - 1 }))}
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={data.page >= data.totalPages}
                    onClick={() => setFilters((f) => ({ ...f, page: (f.page ?? 1) + 1 }))}
                  >
                    <ChevronRight className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center justify-center py-16 rounded-xl border border-zinc-800 bg-[#1a1d2e]">
              <p className="text-zinc-500">No listings match your filters.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
