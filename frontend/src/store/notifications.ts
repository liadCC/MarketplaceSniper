import { create } from 'zustand';

export interface ToastItem {
  id: string;
  type: 'success' | 'error' | 'info' | 'warning';
  title: string;
  description?: string;
}

interface NotificationState {
  toasts: ToastItem[];
  addToast: (item: Omit<ToastItem, 'id'>) => void;
  removeToast: (id: string) => void;
}

export const useNotificationStore = create<NotificationState>((set) => ({
  toasts: [],
  addToast: (item) => {
    const id = Math.random().toString(36).slice(2);
    set((state) => ({ toasts: [...state.toasts, { ...item, id }] }));
    // Auto-remove after 5s
    setTimeout(() => {
      set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) }));
    }, 5000);
  },
  removeToast: (id) =>
    set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
}));

// Convenience toast helper — used by client.ts interceptor
export const toast = {
  success: (title: string, description?: string) => {
    useNotificationStore.getState().addToast({ type: 'success', title, description });
  },
  error: (title: string, description?: string) => {
    useNotificationStore.getState().addToast({ type: 'error', title, description });
  },
  info: (title: string, description?: string) => {
    useNotificationStore.getState().addToast({ type: 'info', title, description });
  },
  warning: (title: string, description?: string) => {
    useNotificationStore.getState().addToast({ type: 'warning', title, description });
  },
};
