import { useQuery } from '@tanstack/react-query';
import {
  getOverview,
  mapOverviewToStats,
  getMarketplaceBreakdown,
  getDealScoreDistribution,
} from '@/api/analytics';
import { OverviewStats } from '@/components/analytics/OverviewStats';
import { MarketplaceChart } from '@/components/analytics/MarketplaceChart';
import { DealScoreChart } from '@/components/analytics/DealScoreChart';
import { Spinner } from '@/components/ui/Spinner';

export default function Analytics() {
  const { data: overview, isLoading: overviewLoading } = useQuery({
    queryKey: ['analytics', 'overview'],
    queryFn: getOverview,
  });

  const { data: marketplaceData, isLoading: mktLoading } = useQuery({
    queryKey: ['analytics', 'marketplace_breakdown'],
    queryFn: getMarketplaceBreakdown,
  });

  const { data: dealScoreData, isLoading: dsLoading } = useQuery({
    queryKey: ['analytics', 'deal_score_distribution'],
    queryFn: getDealScoreDistribution,
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Analytics</h1>
        <p className="text-sm text-zinc-400 mt-0.5">Insights from your deal hunting activity</p>
      </div>

      {/* Overview stats */}
      {overviewLoading ? (
        <div className="flex justify-center py-6"><Spinner /></div>
      ) : overview ? (
        <OverviewStats stats={mapOverviewToStats(overview)} />
      ) : null}

      {/* Charts grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Marketplace breakdown */}
        <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-5">
          <h2 className="font-semibold text-white mb-1">Listings by Marketplace</h2>
          <p className="text-xs text-zinc-500 mb-4">Distribution across platforms</p>
          {mktLoading ? (
            <div className="flex justify-center py-16"><Spinner /></div>
          ) : marketplaceData?.length ? (
            <MarketplaceChart data={marketplaceData} />
          ) : (
            <div className="flex items-center justify-center h-48 text-zinc-500 text-sm">
              No data available
            </div>
          )}
        </div>

        {/* Deal score distribution */}
        <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-5">
          <h2 className="font-semibold text-white mb-1">Deal Score Distribution</h2>
          <p className="text-xs text-zinc-500 mb-4">Quality breakdown of all listings</p>
          {dsLoading ? (
            <div className="flex justify-center py-16"><Spinner /></div>
          ) : dealScoreData?.length ? (
            <DealScoreChart data={dealScoreData} />
          ) : (
            <div className="flex items-center justify-center h-48 text-zinc-500 text-sm">
              No data available
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
