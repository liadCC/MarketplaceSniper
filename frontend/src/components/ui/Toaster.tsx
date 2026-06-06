import * as Toast from '@radix-ui/react-toast';
import { X, CheckCircle, AlertCircle, Info, AlertTriangle } from 'lucide-react';
import { useNotificationStore } from '@/store/notifications';
import { cn } from '@/lib/utils';

const icons = {
  success: <CheckCircle className="h-4 w-4 text-emerald-400" />,
  error: <AlertCircle className="h-4 w-4 text-red-400" />,
  info: <Info className="h-4 w-4 text-blue-400" />,
  warning: <AlertTriangle className="h-4 w-4 text-amber-400" />,
};

export function Toaster() {
  const { toasts, removeToast } = useNotificationStore();

  return (
    <Toast.Provider swipeDirection="right">
      {toasts.map((t) => (
        <Toast.Root
          key={t.id}
          open
          onOpenChange={(open) => !open && removeToast(t.id)}
          className={cn(
            'flex items-start gap-3 rounded-xl border border-zinc-700 bg-[#1a1d2e] p-4 shadow-xl',
            'data-[state=open]:animate-in data-[state=closed]:animate-out data-[swipe=end]:animate-out',
            'data-[state=closed]:fade-out-80 data-[state=open]:slide-in-from-top-full',
            'data-[swipe=end]:slide-out-to-right-full data-[swipe=move]:translate-x-[var(--radix-toast-swipe-move-x)]'
          )}
        >
          <div className="mt-0.5">{icons[t.type]}</div>
          <div className="flex-1">
            <Toast.Title className="text-sm font-semibold text-white">{t.title}</Toast.Title>
            {t.description && (
              <Toast.Description className="text-xs text-zinc-400 mt-0.5">
                {t.description}
              </Toast.Description>
            )}
          </div>
          <Toast.Close asChild>
            <button className="text-zinc-500 hover:text-white transition-colors">
              <X className="h-4 w-4" />
            </button>
          </Toast.Close>
        </Toast.Root>
      ))}
      <Toast.Viewport className="fixed top-4 right-4 z-[100] flex max-h-screen w-full max-w-sm flex-col gap-2 p-4" />
    </Toast.Provider>
  );
}
