import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { getSearches } from '@/api/searches';
import { SearchCard } from '@/components/searches/SearchCard';
import { CreateSearchModal } from '@/components/searches/CreateSearchModal';
import { Button } from '@/components/ui/Button';
import { Spinner } from '@/components/ui/Spinner';

export default function Searches() {
  const [modalOpen, setModalOpen] = useState(false);

  const { data: searches, isLoading } = useQuery({
    queryKey: ['searches'],
    queryFn: getSearches,
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Saved Searches</h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            Automated deal alerts for your criteria
          </p>
        </div>
        <Button onClick={() => setModalOpen(true)}>
          <Plus className="h-4 w-4 mr-2" /> New Search
        </Button>
      </div>

      {isLoading ? (
        <div className="flex justify-center py-12"><Spinner /></div>
      ) : searches?.length ? (
        <div className="space-y-4">
          {searches.map((search) => (
            <SearchCard key={search.id} search={search} />
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center py-16 rounded-xl border border-zinc-800 bg-[#1a1d2e]">
          <p className="text-zinc-400 mb-4">No saved searches yet.</p>
          <Button onClick={() => setModalOpen(true)}>
            <Plus className="h-4 w-4 mr-2" /> Create Your First Search
          </Button>
        </div>
      )}

      <CreateSearchModal open={modalOpen} onOpenChange={setModalOpen} />
    </div>
  );
}
