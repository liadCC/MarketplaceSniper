import { useState, useEffect, useRef } from 'react';
import { useAuthStore } from '@/store/auth';

export interface DealEvent {
  id: string;
  type: 'new_deal' | 'price_drop' | 'scam_detected';
  listing_id: number;
  title: string;
  price: number;
  fair_price: number;
  deal_score: number;
  marketplace: string;
  url: string;
  timestamp: string;
}

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export function useSSE() {
  const [events, setEvents] = useState<DealEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  const accessToken = useAuthStore((s) => s.accessToken);

  useEffect(() => {
    if (!accessToken) return;

    const url = `${BASE_URL}/api/v1/live/deals?token=${encodeURIComponent(accessToken)}`;
    const es = new EventSource(url);
    esRef.current = es;

    es.onopen = () => setConnected(true);

    es.onmessage = (e) => {
      try {
        const data: DealEvent = JSON.parse(e.data);
        setEvents((prev) => [data, ...prev].slice(0, 50));
      } catch {
        // ignore parse errors
      }
    };

    es.onerror = () => {
      setConnected(false);
      es.close();
    };

    return () => {
      es.close();
      setConnected(false);
    };
  }, [accessToken]);

  const clearEvents = () => setEvents([]);

  return { events, connected, clearEvents };
}
