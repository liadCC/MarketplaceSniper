import { TrendingUp, Search, DollarSign, ShieldAlert, BarChart2, Layers } from 'lucide-react';
import type { DashboardStats } from '@/types';
import { formatCurrency } from '@/lib/utils';

interface Props {
  stats: DashboardStats;
}

const stats_config = (stats: DashboardStats) => [
  {
    label: 'Deals Found Today',
    value: stats.dealsFoundToday.toString(),
    icon: TrendingUp,
    color: 'text-emerald-400',
    bg: 'bg-emerald-400/10',
  },
  {
    label: 'Active Searches',
    value: stats.activeSearches.toString(),
    icon: Search,
    color: 'text-indigo-400',
    bg: 'bg-indigo-400/10',
  },
  {
    label: 'Money Saved',
    value: formatCurrency(stats.estimatedMoneySaved),
    icon: DollarSign,
    color: 'text-amber-400',
    bg: 'bg-amber-400/10',
  },
  {
    label: 'Avg Deal Score',
    value: `${Math.round(stats.avgDealScore)}/100`,
    icon: BarChart2,
    color: 'text-purple-400',
    bg: 'bg-purple-400/10',
  },
  {
    label: 'Total Scanned',
    value: stats.totalListingsScanned.toLocaleString(),
    icon: Layers,
    color: 'text-blue-400',
    bg: 'bg-blue-400/10',
  },
  {
    label: 'Scam Alerts Today',
    value: stats.scamAlertsToday.toString(),
    icon: ShieldAlert,
    color: 'text-red-400',
    bg: 'bg-red-400/10',
  },
];

export function OverviewStats({ stats }: Props) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
      {stats_config(stats).map((item) => (
        <div
          key={item.label}
          className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-4"
        >
          <div className={`inline-flex items-center justify-center rounded-lg p-2 ${item.bg} mb-3`}>
            <item.icon className={`h-4 w-4 ${item.color}`} />
          </div>
          <p className="text-2xl font-bold text-white">{item.value}</p>
          <p className="text-xs text-zinc-500 mt-0.5">{item.label}</p>
        </div>
      ))}
    </div>
  );
}
