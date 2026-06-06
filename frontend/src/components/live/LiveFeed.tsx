import { useState } from 'react';
import { Zap, X, ExternalLink } from 'lucide-react';
import { useSSE, type DealEvent } from '@/hooks/useSSE';
import { formatCurrency, getDealScoreColor } from '@/lib/utils';
import { cn } from '@/lib/utils';

interface EventCardProps {
  event: DealEvent;
  onDismiss: (id: string) => void;
}

function EventCard({ event, onDismiss }: EventCardProps) {
  const scoreColor = getDealScoreColor(event.deal_score);
  const savings = event.fair_price - event.price;

  return (
    <div className="animate-in slide-in-from-right-5 fade-in-0 rounded-lg border border-zinc-700 bg-[#1a1d2e] p-3 shadow-lg">
      <div className="flex items-start gap-2">
        <div
          className="flex-shrink-0 flex items-center justify-center h-7 w-7 rounded-full text-xs font-bold"
          style={{ backgroundColor: scoreColor + '20', color: scoreColor }}
        >
          {Math.round(event.deal_score)}
        </div>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-white truncate">{event.title}</p>
          <div className="flex items-center gap-2 mt-0.5">
            <span className="text-sm font-bold text-white">
              {formatCurrency(event.price)}
            </span>
            {savings > 0 && (
              <span className="text-xs text-emerald-400">
                Save {formatCurrency(savings)}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-[10px] capitalize text-zinc-500">
              {event.marketplace.replace('_', ' ')}
            </span>
            <a
              href={event.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[10px] text-indigo-400 hover:text-indigo-300 flex items-center gap-0.5"
            >
              View <ExternalLink className="h-2.5 w-2.5" />
            </a>
          </div>
        </div>
        <button
          onClick={() => onDismiss(event.id)}
          className="flex-shrink-0 text-zinc-600 hover:text-zinc-400 transition-colors"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}

export function LiveFeed() {
  const { events, connected, clearEvents } = useSSE();
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());

  const visibleEvents = events.filter((e) => !dismissed.has(e.id)).slice(0, 10);

  const handleDismiss = (id: string) => {
    setDismissed((prev) => new Set([...prev, id]));
  };

  return (
    <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-5">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <div className={cn(
            'h-2 w-2 rounded-full',
            connected ? 'bg-emerald-400 animate-pulse' : 'bg-zinc-600'
          )} />
          <h3 className="font-semibold text-white text-sm">Live Deal Feed</h3>
          <span className="text-xs text-zinc-500">
            {connected ? 'Connected' : 'Disconnected'}
          </span>
        </div>
        {visibleEvents.length > 0 && (
          <button
            onClick={clearEvents}
            className="text-xs text-zinc-500 hover:text-zinc-300 transition-colors"
          >
            Clear all
          </button>
        )}
      </div>

      {visibleEvents.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-8 text-center">
          <Zap className="h-8 w-8 text-zinc-700 mb-2" />
          <p className="text-sm text-zinc-500">
            {connected ? 'Waiting for live deals...' : 'Connect to see live deals'}
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {visibleEvents.map((event) => (
            <EventCard key={event.id} event={event} onDismiss={handleDismiss} />
          ))}
        </div>
      )}
    </div>
  );
}
