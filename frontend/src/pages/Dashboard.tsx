import { useQuery } from '@tanstack/react-query';
import { getOverview, mapOverviewToStats } from '@/api/analytics';
import { getListings } from '@/api/listings';
import { OverviewStats } from '@/components/analytics/OverviewStats';
import { LiveFeed } from '@/components/live/LiveFeed';
import { ListingCard } from '@/components/listings/ListingCard';
import { Spinner } from '@/components/ui/Spinner';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';

export default function Dashboard() {
  const { data: overview, isLoading: statsLoading } = useQuery({
    queryKey: ['analytics', 'overview'],
    queryFn: getOverview,
    refetchInterval: 60000,
  });

  const { data: listings, isLoading: listingsLoading } = useQuery({
    queryKey: ['listings', { sortBy: 'dealScore', sortOrder: 'desc', pageSize: 6 }],
    queryFn: () => getListings({ sortBy: 'dealScore', sortOrder: 'desc', pageSize: 6 }),
    refetchInterval: 30000,
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Dashboard</h1>
        <p className="text-sm text-zinc-400 mt-0.5">Your deal hunting overview</p>
      </div>

      {/* Stats */}
      {statsLoading ? (
        <div className="flex justify-center py-6"><Spinner /></div>
      ) : overview ? (
        <OverviewStats stats={mapOverviewToStats(overview)} />
      ) : null}

      {/* Grid: Live Feed + Recent Listings */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-1">
          <LiveFeed />
        </div>

        <div className="xl:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-white">Top Deals Right Now</h2>
            <Link
              to="/listings"
              className="flex items-center gap-1 text-sm text-indigo-400 hover:text-indigo-300"
            >
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {listingsLoading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : listings?.items.length ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {listings.items.map((listing) => (
                <ListingCard key={listing.id} listing={listing} />
              ))}
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center py-12 rounded-xl border border-zinc-800 bg-[#1a1d2e]">
              <p className="text-zinc-500">No listings found yet.</p>
              <Link to="/searches" className="text-indigo-400 text-sm mt-2 hover:text-indigo-300">
                Create a saved search to start hunting
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
