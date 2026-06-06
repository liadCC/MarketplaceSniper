import { Outlet, useNavigate } from 'react-router-dom';
import { Bell, LogOut, User, ChevronDown } from 'lucide-react';
import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { useQuery } from '@tanstack/react-query';
import { Sidebar } from './Sidebar';
import { useAuth } from '@/hooks/useAuth';
import { getAlerts } from '@/api/alerts';

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const { data: alerts } = useQuery({
    queryKey: ['alerts'],
    queryFn: getAlerts,
    refetchInterval: 30000,
  });

  const unreadCount = alerts?.filter((a) => !a.isRead).length ?? 0;

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen bg-[#0f1117] text-white">
      <Sidebar />
      <div className="ml-60 flex flex-col min-h-screen">
        {/* Header */}
        <header className="sticky top-0 z-30 h-14 border-b border-zinc-800 bg-[#0f1117]/80 backdrop-blur-sm flex items-center justify-end gap-3 px-6">
          {/* Alerts bell */}
          <button
            onClick={() => navigate('/alerts')}
            className="relative rounded-lg p-2 text-zinc-400 hover:bg-zinc-800 hover:text-white transition-colors"
          >
            <Bell className="h-5 w-5" />
            {unreadCount > 0 && (
              <span className="absolute -top-0.5 -right-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-indigo-600 text-[10px] font-bold text-white">
                {unreadCount > 9 ? '9+' : unreadCount}
              </span>
            )}
          </button>

          {/* User menu */}
          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <button className="flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors">
                <div className="flex h-7 w-7 items-center justify-center rounded-full bg-indigo-600 text-white text-xs font-bold">
                  {user?.username?.[0]?.toUpperCase() ?? 'U'}
                </div>
                <span className="hidden sm:inline">{user?.username}</span>
                <ChevronDown className="h-3.5 w-3.5 text-zinc-500" />
              </button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content
                align="end"
                className="z-50 min-w-40 rounded-lg border border-zinc-800 bg-[#1a1d2e] p-1 shadow-xl"
              >
                <DropdownMenu.Item
                  className="flex items-center gap-2 rounded-md px-3 py-2 text-sm text-zinc-300 hover:bg-zinc-800 hover:text-white cursor-pointer outline-none"
                  onSelect={() => navigate('/profile')}
                >
                  <User className="h-4 w-4" /> Profile
                </DropdownMenu.Item>
                <DropdownMenu.Separator className="my-1 h-px bg-zinc-800" />
                <DropdownMenu.Item
                  className="flex items-center gap-2 rounded-md px-3 py-2 text-sm text-red-400 hover:bg-red-600/10 cursor-pointer outline-none"
                  onSelect={handleLogout}
                >
                  <LogOut className="h-4 w-4" /> Logout
                </DropdownMenu.Item>
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        </header>

        {/* Main content */}
        <main className="flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
