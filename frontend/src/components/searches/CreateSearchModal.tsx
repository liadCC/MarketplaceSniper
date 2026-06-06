import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Modal } from '@/components/ui/Modal';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { createSearch } from '@/api/searches';
import type { Marketplace, NotificationChannel, CheckInterval } from '@/types';
import { cn } from '@/lib/utils';
import { toast } from '@/store/notifications';

const schema = z.object({
  name: z.string().min(1, 'Name is required'),
  keywords: z.string().min(1, 'At least one keyword required'),
  marketplaces: z.array(z.string()).min(1, 'Select at least one marketplace'),
  minPrice: z.number().optional(),
  maxPrice: z.number().optional(),
  condition: z.enum(['any', 'new', 'used']),
  checkInterval: z.enum(['5min', '15min', '30min', '1hr']),
  notificationChannels: z.array(z.string()),
});

type FormData = z.infer<typeof schema>;

const MARKETPLACES: { value: Marketplace; label: string }[] = [
  { value: 'facebook', label: 'Facebook' },
  { value: 'ebay', label: 'eBay' },
  { value: 'mercari', label: 'Mercari' },
  { value: 'yahoo_auctions', label: 'Yahoo Auctions' },
  { value: 'yad2', label: 'Yad2' },
];

const CHANNELS: { value: NotificationChannel; label: string }[] = [
  { value: 'email', label: 'Email' },
  { value: 'discord', label: 'Discord' },
  { value: 'telegram', label: 'Telegram' },
];

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CreateSearchModal({ open, onOpenChange }: Props) {
  const queryClient = useQueryClient();
  const { register, control, handleSubmit, reset, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: {
      condition: 'any',
      checkInterval: '15min',
      marketplaces: [],
      notificationChannels: [],
    },
  });

  const mutation = useMutation({
    mutationFn: (data: FormData) =>
      createSearch({
        name: data.name,
        keywords: data.keywords.split(',').map((k) => k.trim()),
        marketplaces: data.marketplaces as Marketplace[],
        minPrice: data.minPrice,
        maxPrice: data.maxPrice,
        condition: data.condition,
        checkInterval: data.checkInterval as CheckInterval,
        notificationChannels: data.notificationChannels as NotificationChannel[],
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['searches'] });
      toast.success('Search created!');
      reset();
      onOpenChange(false);
    },
    onError: () => toast.error('Failed to create search'),
  });

  const toggleItem = (
    value: string,
    current: string[],
    onChange: (v: string[]) => void
  ) => {
    if (current.includes(value)) {
      onChange(current.filter((x) => x !== value));
    } else {
      onChange([...current, value]);
    }
  };

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="Create Saved Search"
      description="Set up automated deal hunting with custom criteria."
      className="max-w-xl"
    >
      <form onSubmit={handleSubmit((data) => mutation.mutate(data))} className="space-y-4">
        <div>
          <label className="block text-xs text-zinc-400 mb-1.5">Search Name</label>
          <Input {...register('name')} placeholder="e.g. MacBook Pro deals" />
          {errors.name && <p className="text-xs text-red-400 mt-1">{errors.name.message}</p>}
        </div>

        <div>
          <label className="block text-xs text-zinc-400 mb-1.5">
            Keywords <span className="text-zinc-600">(comma separated)</span>
          </label>
          <Input {...register('keywords')} placeholder="macbook pro, apple laptop" />
          {errors.keywords && <p className="text-xs text-red-400 mt-1">{errors.keywords.message}</p>}
        </div>

        <div>
          <label className="block text-xs text-zinc-400 mb-1.5">Marketplaces</label>
          <Controller
            control={control}
            name="marketplaces"
            render={({ field }) => (
              <div className="flex flex-wrap gap-1.5">
                {MARKETPLACES.map((m) => (
                  <button
                    key={m.value}
                    type="button"
                    onClick={() => toggleItem(m.value, field.value, field.onChange)}
                    className={cn(
                      'rounded-full px-2.5 py-1 text-xs font-medium border transition-colors',
                      field.value.includes(m.value)
                        ? 'bg-indigo-600 border-indigo-500 text-white'
                        : 'border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-white'
                    )}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            )}
          />
          {errors.marketplaces && (
            <p className="text-xs text-red-400 mt-1">{errors.marketplaces.message}</p>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs text-zinc-400 mb-1.5">Min Price ($)</label>
            <Input
              type="number"
              {...register('minPrice', { valueAsNumber: true })}
              placeholder="0"
            />
          </div>
          <div>
            <label className="block text-xs text-zinc-400 mb-1.5">Max Price ($)</label>
            <Input
              type="number"
              {...register('maxPrice', { valueAsNumber: true })}
              placeholder="Any"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs text-zinc-400 mb-1.5">Condition</label>
            <select
              {...register('condition')}
              className="h-9 w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 text-sm text-white"
            >
              <option value="any">Any</option>
              <option value="new">New</option>
              <option value="used">Used</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-zinc-400 mb-1.5">Check Interval</label>
            <select
              {...register('checkInterval')}
              className="h-9 w-full rounded-md border border-zinc-700 bg-zinc-900 px-3 text-sm text-white"
            >
              <option value="5min">Every 5 min</option>
              <option value="15min">Every 15 min</option>
              <option value="30min">Every 30 min</option>
              <option value="1hr">Every hour</option>
            </select>
          </div>
        </div>

        <div>
          <label className="block text-xs text-zinc-400 mb-1.5">Notification Channels</label>
          <Controller
            control={control}
            name="notificationChannels"
            render={({ field }) => (
              <div className="flex gap-1.5">
                {CHANNELS.map((c) => (
                  <button
                    key={c.value}
                    type="button"
                    onClick={() => toggleItem(c.value, field.value, field.onChange)}
                    className={cn(
                      'rounded-full px-3 py-1 text-xs font-medium border transition-colors',
                      field.value.includes(c.value)
                        ? 'bg-indigo-600 border-indigo-500 text-white'
                        : 'border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-white'
                    )}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
            )}
          />
        </div>

        <div className="flex gap-2 pt-2">
          <Button type="submit" className="flex-1" disabled={mutation.isPending}>
            {mutation.isPending ? 'Creating...' : 'Create Search'}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
          >
            Cancel
          </Button>
        </div>
      </form>
    </Modal>
  );
}
