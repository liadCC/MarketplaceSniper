import { useForm, Controller } from 'react-hook-form';
import type { ListingFilters, Marketplace, Condition } from '@/types';
import { Input } from '@/components/ui/Input';
import { Button } from '@/components/ui/Button';
import { cn } from '@/lib/utils';

const MARKETPLACES: { value: Marketplace; label: string }[] = [
  { value: 'facebook', label: 'Facebook' },
  { value: 'ebay', label: 'eBay' },
  { value: 'mercari', label: 'Mercari' },
  { value: 'yahoo_auctions', label: 'Yahoo Auctions' },
  { value: 'yad2', label: 'Yad2' },
];

const CONDITIONS: { value: Condition; label: string }[] = [
  { value: 'any', label: 'Any' },
  { value: 'new', label: 'New' },
  { value: 'used', label: 'Used' },
];

interface Props {
  defaultValues?: Partial<ListingFilters>;
  onApply: (filters: ListingFilters) => void;
}

export function ListingFiltersPanel({ defaultValues, onApply }: Props) {
  const { register, control, handleSubmit, reset, watch } = useForm<ListingFilters>({
    defaultValues: {
      condition: 'any',
      sortBy: 'dealScore',
      sortOrder: 'desc',
      pageSize: 20,
      ...defaultValues,
    },
  });

  const toggleMarketplace = (
    value: Marketplace,
    current: Marketplace[],
    onChange: (v: Marketplace[]) => void
  ) => {
    if (current.includes(value)) {
      onChange(current.filter((m) => m !== value));
    } else {
      onChange([...current, value]);
    }
  };

  return (
    <form
      onSubmit={handleSubmit(onApply)}
      className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-5 space-y-5"
    >
      <h3 className="font-semibold text-white text-sm">Filters</h3>

      {/* Search */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">Keyword Search</label>
        <Input {...register('search')} placeholder="e.g. MacBook Pro M2..." />
      </div>

      {/* Marketplaces */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">Marketplaces</label>
        <Controller
          control={control}
          name="marketplace"
          render={({ field }) => (
            <div className="flex flex-wrap gap-1.5">
              {MARKETPLACES.map((m) => (
                <button
                  key={m.value}
                  type="button"
                  onClick={() =>
                    toggleMarketplace(m.value, field.value ?? [], field.onChange)
                  }
                  className={cn(
                    'rounded-full px-2.5 py-1 text-xs font-medium border transition-colors',
                    (field.value ?? []).includes(m.value)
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
      </div>

      {/* Price range */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">Price Range ($)</label>
        <div className="flex gap-2 items-center">
          <Input
            type="number"
            {...register('minPrice', { valueAsNumber: true })}
            placeholder="Min"
          />
          <span className="text-zinc-600">—</span>
          <Input
            type="number"
            {...register('maxPrice', { valueAsNumber: true })}
            placeholder="Max"
          />
        </div>
      </div>

      {/* Deal score */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">
          Min Deal Score: <span className="text-white">{watch('minDealScore') ?? 0}</span>
        </label>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          {...register('minDealScore', { valueAsNumber: true })}
          className="w-full accent-indigo-500"
        />
      </div>

      {/* Max scam probability */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">
          Max Scam Risk: <span className="text-white">{Math.round((watch('maxScamProbability') ?? 1) * 100)}%</span>
        </label>
        <input
          type="range"
          min={0}
          max={1}
          step={0.05}
          {...register('maxScamProbability', { valueAsNumber: true })}
          className="w-full accent-indigo-500"
        />
      </div>

      {/* Condition */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">Condition</label>
        <div className="flex gap-1.5">
          {CONDITIONS.map((c) => (
            <label key={c.value} className="flex-1">
              <input type="radio" {...register('condition')} value={c.value} className="sr-only" />
              <span
                className={cn(
                  'block text-center rounded-md px-2 py-1.5 text-xs font-medium cursor-pointer border transition-colors',
                  watch('condition') === c.value
                    ? 'bg-indigo-600 border-indigo-500 text-white'
                    : 'border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-white'
                )}
              >
                {c.label}
              </span>
            </label>
          ))}
        </div>
      </div>

      {/* Sort */}
      <div>
        <label className="block text-xs text-zinc-400 mb-1.5">Sort By</label>
        <div className="flex gap-2">
          <select
            {...register('sortBy')}
            className="flex-1 h-9 rounded-md border border-zinc-700 bg-zinc-900 px-3 text-sm text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="dealScore">Deal Score</option>
            <option value="price">Price</option>
            <option value="listedAt">Date Listed</option>
            <option value="estimatedSavings">Savings</option>
          </select>
          <select
            {...register('sortOrder')}
            className="h-9 rounded-md border border-zinc-700 bg-zinc-900 px-3 text-sm text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="desc">↓ Desc</option>
            <option value="asc">↑ Asc</option>
          </select>
        </div>
      </div>

      {/* Actions */}
      <div className="flex gap-2 pt-1">
        <Button type="submit" className="flex-1">Apply Filters</Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => reset()}
        >
          Reset
        </Button>
      </div>
    </form>
  );
}
