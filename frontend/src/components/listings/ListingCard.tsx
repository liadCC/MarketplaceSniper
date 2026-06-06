import { useState } from 'react';
import { Heart, ExternalLink, AlertTriangle, Star } from 'lucide-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import type { Listing } from '@/types';
import { addToWatchlist, removeFromWatchlist } from '@/api/watchlist';
import { DealScoreRing } from './DealScoreRing';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { formatCurrency, formatRelativeTime, cn } from '@/lib/utils';
import { toast } from '@/store/notifications';

const MARKETPLACE_COLORS: Record<string, string> = {
  facebook: 'bg-blue-600',
  ebay: 'bg-yellow-500',
  mercari: 'bg-red-500',
  yahoo_auctions: 'bg-purple-600',
  yad2: 'bg-orange-500',
};

interface ListingCardProps {
  listing: Listing;
  watchlistItemId?: number;
}

export function ListingCard({ listing, watchlistItemId }: ListingCardProps) {
  const queryClient = useQueryClient();
  const [isWatched, setIsWatched] = useState(listing.isWatched ?? !!watchlistItemId);
  const [watchId, setWatchId] = useState<number | undefined>(watchlistItemId);

  const addMutation = useMutation({
    mutationFn: () => addToWatchlist(listing.id),
    onSuccess: (item) => {
      setIsWatched(true);
      setWatchId(item.id);
      queryClient.invalidateQueries({ queryKey: ['watchlist'] });
      toast.success('Added to watchlist');
    },
    onError: () => toast.error('Failed to add to watchlist'),
  });

  const removeMutation = useMutation({
    mutationFn: () => removeFromWatchlist(watchId!),
    onSuccess: () => {
      setIsWatched(false);
      setWatchId(undefined);
      queryClient.invalidateQueries({ queryKey: ['watchlist'] });
      toast.info('Removed from watchlist');
    },
    onError: () => toast.error('Failed to remove from watchlist'),
  });

  const handleWatchToggle = () => {
    if (isWatched && watchId) {
      removeMutation.mutate();
    } else {
      addMutation.mutate();
    }
  };

  const isHighScam = listing.scamProbability > 0.3;
  const savings = listing.estimatedSavings;
  const savingsPct = listing.fairPrice > 0
    ? Math.round(((listing.fairPrice - listing.price) / listing.fairPrice) * 100)
    : 0;

  return (
    <div className="group rounded-xl border border-zinc-800 bg-[#1a1d2e] overflow-hidden hover:border-zinc-700 transition-colors">
      {/* Image */}
      <div className="relative h-44 bg-zinc-900 overflow-hidden">
        {listing.images[0] ? (
          <img
            src={listing.images[0]}
            alt={listing.title}
            className="h-full w-full object-cover group-hover:scale-105 transition-transform duration-300"
          />
        ) : (
          <div className="h-full w-full flex items-center justify-center text-zinc-700">
            <ShoppingBagIcon />
          </div>
        )}

        {/* Marketplace badge */}
        <span
          className={cn(
            'absolute top-2 left-2 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase text-white',
            MARKETPLACE_COLORS[listing.marketplace] ?? 'bg-zinc-700'
          )}
        >
          {listing.marketplace.replace('_', ' ')}
        </span>

        {/* Scam badge */}
        {isHighScam && (
          <span className="absolute top-2 right-2 flex items-center gap-1 rounded-full bg-red-600 px-2 py-0.5 text-[10px] font-bold text-white">
            <AlertTriangle className="h-3 w-3" />
            SCAM RISK
          </span>
        )}
      </div>

      {/* Content */}
      <div className="p-4">
        <div className="flex items-start gap-3">
          <div className="flex-1 min-w-0">
            <h3 className="text-sm font-medium text-white truncate leading-5">{listing.title}</h3>
            <p className="text-xs text-zinc-500 mt-0.5">{listing.location}</p>
          </div>
          <DealScoreRing score={listing.dealScore} size={48} strokeWidth={4} />
        </div>

        {/* Prices */}
        <div className="mt-3 flex items-baseline gap-2">
          <span className="text-xl font-bold text-white">
            {formatCurrency(listing.price, listing.currency)}
          </span>
          <span className="text-sm text-zinc-500 line-through">
            {formatCurrency(listing.fairPrice, listing.currency)}
          </span>
          {savingsPct > 0 && (
            <Badge variant="success" className="text-[10px] py-0 px-1.5">
              -{savingsPct}%
            </Badge>
          )}
        </div>

        {savings > 0 && (
          <p className="text-xs text-emerald-400 mt-1">
            Save {formatCurrency(savings, listing.currency)}
          </p>
        )}

        {/* Seller */}
        {listing.sellerInfo && (
          <div className="mt-2 flex items-center gap-1.5 text-xs text-zinc-500">
            <span>{listing.sellerInfo.name}</span>
            {listing.sellerInfo.rating && (
              <>
                <span>·</span>
                <Star className="h-3 w-3 text-amber-400 fill-amber-400" />
                <span>{listing.sellerInfo.rating.toFixed(1)}</span>
              </>
            )}
            {listing.sellerInfo.verified && (
              <Badge variant="outline" className="text-[10px] py-0 px-1 border-emerald-700 text-emerald-400">
                Verified
              </Badge>
            )}
          </div>
        )}

        <p className="text-[11px] text-zinc-600 mt-1">{formatRelativeTime(listing.listedAt)}</p>

        {/* Actions */}
        <div className="mt-3 flex gap-2">
          <Button
            size="sm"
            variant={isWatched ? 'secondary' : 'outline'}
            className={cn('flex-1', isWatched && 'text-red-400 border-red-800')}
            onClick={handleWatchToggle}
            disabled={addMutation.isPending || removeMutation.isPending}
          >
            <Heart className={cn('h-3.5 w-3.5 mr-1.5', isWatched && 'fill-red-400 text-red-400')} />
            {isWatched ? 'Watching' : 'Watch'}
          </Button>
          <Button size="sm" variant="ghost" asChild>
            <a href={listing.url} target="_blank" rel="noopener noreferrer">
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </Button>
        </div>
      </div>
    </div>
  );
}

function ShoppingBagIcon() {
  return (
    <svg className="h-12 w-12" fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
        d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z" />
    </svg>
  );
}
