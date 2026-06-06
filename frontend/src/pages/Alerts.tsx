import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { BellOff, CheckCheck, TrendingDown, AlertTriangle, Package } from 'lucide-react';
import { getAlerts, markRead } from '@/api/alerts';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { Spinner } from '@/components/ui/Spinner';
import { formatRelativeTime } from '@/lib/utils';
import { cn } from '@/lib/utils';
import { toast } from '@/store/notifications';
import type { Alert } from '@/types';

const ALERT_ICONS: Record<Alert['type'], React.ReactNode> = {
  deal_found: <TrendingDown className="h-4 w-4 text-emerald-400" />,
  scam_detected: <AlertTriangle className="h-4 w-4 text-red-400" />,
  price_drop: <TrendingDown className="h-4 w-4 text-blue-400" />,
  new_listing: <Package className="h-4 w-4 text-indigo-400" />,
};

const ALERT_COLORS: Record<Alert['type'], string> = {
  deal_found: 'bg-emerald-400/10',
  scam_detected: 'bg-red-400/10',
  price_drop: 'bg-blue-400/10',
  new_listing: 'bg-indigo-400/10',
};

export default function Alerts() {
  const queryClient = useQueryClient();

  const { data: alerts, isLoading } = useQuery({
    queryKey: ['alerts'],
    queryFn: getAlerts,
    refetchInterval: 30000,
  });

  const markReadMutation = useMutation({
    mutationFn: markRead,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['alerts'] });
    },
    onError: () => toast.error('Failed to mark as read'),
  });

  const unreadAlerts = alerts?.filter((a) => !a.isRead) ?? [];

  return (
    <div className="space-y-6 max-w-2xl">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Alerts</h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            {unreadAlerts.length > 0 ? `${unreadAlerts.length} unread` : 'All caught up'}
          </p>
        </div>
        {unreadAlerts.length > 0 && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              unreadAlerts.forEach((a) => markReadMutation.mutate(a.id));
            }}
          >
            <CheckCheck className="h-4 w-4 mr-1.5" /> Mark all read
          </Button>
        )}
      </div>

      {isLoading ? (
        <div className="flex justify-center py-12"><Spinner /></div>
      ) : alerts?.length ? (
        <div className="space-y-2">
          {alerts.map((alert) => (
            <div
              key={alert.id}
              className={cn(
                'rounded-xl border p-4 transition-colors',
                alert.isRead
                  ? 'border-zinc-800 bg-[#1a1d2e]'
                  : 'border-zinc-700 bg-[#1a1d2e]'
              )}
            >
              <div className="flex items-start gap-3">
                <div className={cn('rounded-lg p-2 flex-shrink-0', ALERT_COLORS[alert.type])}>
                  {ALERT_ICONS[alert.type]}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-start justify-between gap-2">
                    <p className={cn('text-sm', alert.isRead ? 'text-zinc-400' : 'text-white font-medium')}>
                      {alert.message}
                    </p>
                    {!alert.isRead && (
                      <span className="flex-shrink-0 h-2 w-2 rounded-full bg-indigo-500 mt-1.5" />
                    )}
                  </div>
                  <div className="flex items-center gap-3 mt-1">
                    <span className="text-xs text-zinc-600">{formatRelativeTime(alert.createdAt)}</span>
                    <Badge variant="outline" className="text-[10px] capitalize py-0 px-1.5">
                      {alert.type.replace('_', ' ')}
                    </Badge>
                  </div>
                </div>
                {!alert.isRead && (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="flex-shrink-0 h-7 px-2 text-xs text-zinc-500 hover:text-white"
                    onClick={() => markReadMutation.mutate(alert.id)}
                  >
                    Mark read
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center py-16 rounded-xl border border-zinc-800 bg-[#1a1d2e]">
          <BellOff className="h-12 w-12 text-zinc-700 mb-4" />
          <p className="text-zinc-400">No alerts yet.</p>
          <p className="text-sm text-zinc-600 mt-1">
            Alerts will appear here when deals are found.
          </p>
        </div>
      )}
    </div>
  );
}
