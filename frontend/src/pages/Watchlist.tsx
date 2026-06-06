import { useQuery } from '@tanstack/react-query';
import { Heart } from 'lucide-react';
import { getWatchlist } from '@/api/watchlist';
import { ListingCard } from '@/components/listings/ListingCard';
import { Spinner } from '@/components/ui/Spinner';
import { Link } from 'react-router-dom';

export default function Watchlist() {
  const { data: watchlist, isLoading } = useQuery({
    queryKey: ['watchlist'],
    queryFn: getWatchlist,
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Watchlist</h1>
        <p className="text-sm text-zinc-400 mt-0.5">
          {watchlist ? `${watchlist.length} items saved` : 'Listings you are tracking'}
        </p>
      </div>

      {isLoading ? (
        <div className="flex justify-center py-12"><Spinner /></div>
      ) : watchlist?.length ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {watchlist.map((item) => (
            <Link key={item.id} to={`/listings/${item.listingId}`} className="block">
              <ListingCard
                listing={item.listing}
                watchlistItemId={item.id}
              />
            </Link>
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center py-16 rounded-xl border border-zinc-800 bg-[#1a1d2e]">
          <Heart className="h-12 w-12 text-zinc-700 mb-4" />
          <p className="text-zinc-400 mb-2">Your watchlist is empty.</p>
          <p className="text-sm text-zinc-600">
            Click the heart icon on any listing to start tracking it.
          </p>
          <Link to="/listings" className="mt-4 text-indigo-400 text-sm hover:text-indigo-300">
            Browse listings
          </Link>
        </div>
      )}
    </div>
  );
}
