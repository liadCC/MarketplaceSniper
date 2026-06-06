import { Trash2, Clock, Package } from 'lucide-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import type { SavedSearch } from '@/types';
import { deleteSearch } from '@/api/searches';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { formatRelativeTime } from '@/lib/utils';
import { toast } from '@/store/notifications';

interface Props {
  search: SavedSearch;
}

export function SearchCard({ search }: Props) {
  const queryClient = useQueryClient();

  const deleteMutation = useMutation({
    mutationFn: () => deleteSearch(search.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['searches'] });
      toast.success('Search deleted');
    },
    onError: () => toast.error('Failed to delete search'),
  });

  return (
    <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h3 className="font-semibold text-white">{search.name}</h3>
            <Badge variant={search.isActive ? 'success' : 'secondary'}>
              {search.isActive ? 'Active' : 'Paused'}
            </Badge>
          </div>

          <div className="mt-1.5 flex items-center gap-1.5 flex-wrap">
            {search.marketplaces.map((m) => (
              <Badge key={m} variant="outline" className="text-[10px] capitalize">
                {m.replace('_', ' ')}
              </Badge>
            ))}
          </div>

          <div className="mt-2 flex items-center gap-4 text-xs text-zinc-500">
            <span className="flex items-center gap-1">
              <Package className="h-3.5 w-3.5" />
              {search.totalFound} found
            </span>
            <span className="flex items-center gap-1">
              <Clock className="h-3.5 w-3.5" />
              Every {search.checkInterval}
            </span>
            {search.lastRunAt && (
              <span>Last run {formatRelativeTime(search.lastRunAt)}</span>
            )}
          </div>

          {(search.minPrice || search.maxPrice) && (
            <p className="text-xs text-zinc-500 mt-1">
              Price:{' '}
              {search.minPrice ? `$${search.minPrice}` : '$0'} –{' '}
              {search.maxPrice ? `$${search.maxPrice}` : '∞'}
            </p>
          )}
        </div>

        <div className="flex gap-1.5 flex-shrink-0">
          <Button
            size="icon"
            variant="ghost"
            className="h-8 w-8 text-zinc-400 hover:text-white"
            disabled={deleteMutation.isPending}
            onClick={() => {
              if (confirm('Delete this search?')) deleteMutation.mutate();
            }}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}
