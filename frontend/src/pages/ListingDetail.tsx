import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeft,
  ExternalLink,
  Heart,
  AlertTriangle,
  Star,
  MapPin,
  Calendar,
  Shield,
} from 'lucide-react';
import { getListing } from '@/api/listings';
import { getPriceTrends } from '@/api/analytics';
import { addToWatchlist, removeFromWatchlist, getWatchlist } from '@/api/watchlist';
import { DealScoreRing } from '@/components/listings/DealScoreRing';
import { PriceTrendChart } from '@/components/analytics/PriceTrendChart';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';
import { formatCurrency, formatRelativeTime, getDealScoreLabel } from '@/lib/utils';
import { toast } from '@/store/notifications';

const MARKETPLACE_LABELS: Record<string, string> = {
  facebook: 'Facebook Marketplace',
  ebay: 'eBay',
  mercari: 'Mercari',
  yahoo_auctions: 'Yahoo Auctions',
  yad2: 'Yad2',
};

export default function ListingDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: listing, isLoading } = useQuery({
    queryKey: ['listing', id],
    queryFn: () => getListing(Number(id)),
    enabled: !!id,
  });

  const { data: watchlist } = useQuery({
    queryKey: ['watchlist'],
    queryFn: getWatchlist,
  });

  const { data: priceTrends } = useQuery({
    queryKey: ['price-trends', listing?.externalId],
    queryFn: () => getPriceTrends(listing!.externalId),
    enabled: !!listing?.externalId,
  });

  const watchlistItem = watchlist?.find((w) => w.listingId === listing?.id);
  const isWatched = listing?.isWatched ?? !!watchlistItem;

  const addMutation = useMutation({
    mutationFn: () => addToWatchlist(listing!.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['watchlist'] });
      toast.success('Added to watchlist');
    },
  });

  const removeMutation = useMutation({
    mutationFn: () => removeFromWatchlist(watchlistItem!.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['watchlist'] });
      toast.info('Removed from watchlist');
    },
  });

  if (isLoading) {
    return (
      <div className="flex justify-center py-24">
        <Spinner size="lg" />
      </div>
    );
  }

  if (!listing) {
    return (
      <div className="text-center py-16">
        <p className="text-zinc-400">Listing not found.</p>
        <Button variant="ghost" onClick={() => navigate(-1)} className="mt-4">
          Go back
        </Button>
      </div>
    );
  }

  const isHighScam = listing.scamProbability > 0.3;
  const savings = listing.estimatedSavings;
  const savingsPct = listing.fairPrice > 0
    ? Math.round(((listing.fairPrice - listing.price) / listing.fairPrice) * 100)
    : 0;

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Back button */}
      <Button variant="ghost" size="sm" onClick={() => navigate(-1)}>
        <ArrowLeft className="h-4 w-4 mr-1.5" /> Back to listings
      </Button>

      {/* Main card */}
      <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] overflow-hidden">
        {/* Image gallery */}
        {listing.images.length > 0 && (
          <div className="h-64 sm:h-80 overflow-hidden">
            <img
              src={listing.images[0]}
              alt={listing.title}
              className="w-full h-full object-cover"
            />
          </div>
        )}

        <div className="p-6">
          <div className="flex items-start gap-4">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap mb-1">
                <Badge variant="secondary" className="capitalize text-xs">
                  {MARKETPLACE_LABELS[listing.marketplace] ?? listing.marketplace}
                </Badge>
                <Badge variant="outline" className="text-xs capitalize">{listing.condition}</Badge>
                {isHighScam && (
                  <Badge variant="destructive" className="text-xs">
                    <AlertTriangle className="h-3 w-3 mr-1" /> High Scam Risk
                  </Badge>
                )}
              </div>
              <h1 className="text-xl font-bold text-white">{listing.title}</h1>
            </div>
            <DealScoreRing score={listing.dealScore} size={64} strokeWidth={5} />
          </div>

          <p className="text-sm text-zinc-400 mt-1 capitalize">{getDealScoreLabel(listing.dealScore)}</p>

          {/* Pricing */}
          <div className="mt-4 flex items-baseline gap-3 flex-wrap">
            <span className="text-3xl font-bold text-white">
              {formatCurrency(listing.price, listing.currency)}
            </span>
            <span className="text-lg text-zinc-500 line-through">
              {formatCurrency(listing.fairPrice, listing.currency)}
            </span>
            {savingsPct > 0 && (
              <Badge variant="success">Save {savingsPct}%</Badge>
            )}
          </div>

          {savings > 0 && (
            <p className="text-emerald-400 text-sm mt-1">
              Estimated savings: {formatCurrency(savings, listing.currency)}
            </p>
          )}

          {/* Meta */}
          <div className="mt-4 grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div>
              <p className="text-xs text-zinc-500">Location</p>
              <p className="text-sm text-white mt-0.5 flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5 text-zinc-500" />
                {listing.location || 'N/A'}
              </p>
            </div>
            <div>
              <p className="text-xs text-zinc-500">Listed</p>
              <p className="text-sm text-white mt-0.5 flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5 text-zinc-500" />
                {formatRelativeTime(listing.listedAt)}
              </p>
            </div>
            <div>
              <p className="text-xs text-zinc-500">Confidence</p>
              <p className="text-sm text-white mt-0.5">
                {Math.round(listing.confidenceLevel * 100)}%
              </p>
            </div>
            <div>
              <p className="text-xs text-zinc-500">Scam Risk</p>
              <p className={`text-sm mt-0.5 flex items-center gap-1 ${isHighScam ? 'text-red-400' : 'text-emerald-400'}`}>
                <Shield className="h-3.5 w-3.5" />
                {Math.round(listing.scamProbability * 100)}%
              </p>
            </div>
          </div>

          {/* Seller */}
          {listing.sellerInfo && (
            <div className="mt-4 p-4 rounded-lg bg-zinc-900 border border-zinc-800">
              <h3 className="text-xs text-zinc-500 mb-2">Seller</h3>
              <div className="flex items-center gap-3">
                <div className="h-9 w-9 rounded-full bg-zinc-700 flex items-center justify-center text-sm font-bold text-white">
                  {listing.sellerInfo.name[0]?.toUpperCase()}
                </div>
                <div>
                  <p className="text-sm font-medium text-white">{listing.sellerInfo.name}</p>
                  <div className="flex items-center gap-2 text-xs text-zinc-500">
                    {listing.sellerInfo.rating && (
                      <span className="flex items-center gap-0.5">
                        <Star className="h-3 w-3 text-amber-400 fill-amber-400" />
                        {listing.sellerInfo.rating.toFixed(1)}
                        {listing.sellerInfo.reviewCount && ` (${listing.sellerInfo.reviewCount})`}
                      </span>
                    )}
                    {listing.sellerInfo.verified && (
                      <Badge variant="success" className="text-[10px] py-0">Verified</Badge>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Description */}
          {listing.description && (
            <div className="mt-4">
              <h3 className="text-xs text-zinc-500 mb-2">Description</h3>
              <p className="text-sm text-zinc-300 whitespace-pre-wrap">{listing.description}</p>
            </div>
          )}

          {/* Scam flags */}
          {listing.scamFlags.length > 0 && (
            <div className="mt-4 p-4 rounded-lg bg-red-600/10 border border-red-600/20">
              <h3 className="text-xs text-red-400 mb-2 flex items-center gap-1">
                <AlertTriangle className="h-3.5 w-3.5" /> Scam Flags Detected
              </h3>
              <ul className="space-y-1">
                {listing.scamFlags.map((flag) => (
                  <li key={flag} className="text-xs text-red-300">• {flag}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Actions */}
          <div className="mt-6 flex gap-3">
            <Button
              variant={isWatched ? 'secondary' : 'outline'}
              className={isWatched ? 'text-red-400' : ''}
              onClick={() => isWatched ? removeMutation.mutate() : addMutation.mutate()}
              disabled={addMutation.isPending || removeMutation.isPending}
            >
              <Heart className={`h-4 w-4 mr-2 ${isWatched ? 'fill-red-400 text-red-400' : ''}`} />
              {isWatched ? 'Remove from Watchlist' : 'Add to Watchlist'}
            </Button>
            <Button asChild>
              <a href={listing.url} target="_blank" rel="noopener noreferrer">
                <ExternalLink className="h-4 w-4 mr-2" /> View on {MARKETPLACE_LABELS[listing.marketplace] ?? listing.marketplace}
              </a>
            </Button>
          </div>
        </div>
      </div>

      {/* Price trends */}
      {priceTrends && priceTrends.length > 0 && (
        <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-5">
          <h2 className="font-semibold text-white mb-4">Price History</h2>
          <PriceTrendChart data={priceTrends} />
        </div>
      )}
    </div>
  );
}
