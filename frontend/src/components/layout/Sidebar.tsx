import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  ShoppingBag,
  Search,
  Heart,
  BarChart2,
  Bot,
  Bell,
  Crosshair,
} from 'lucide-react';
import { cn } from '@/lib/utils';

const navItems = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/listings', label: 'Listings', icon: ShoppingBag },
  { to: '/searches', label: 'Saved Searches', icon: Search },
  { to: '/watchlist', label: 'Watchlist', icon: Heart },
  { to: '/analytics', label: 'Analytics', icon: BarChart2 },
  { to: '/ai-assistant', label: 'AI Assistant', icon: Bot },
  { to: '/alerts', label: 'Alerts', icon: Bell },
];

export function Sidebar() {
  return (
    <aside className="fixed left-0 top-0 h-full w-60 bg-[#1a1d2e] border-r border-zinc-800 flex flex-col z-40">
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-5 py-5 border-b border-zinc-800">
        <div className="flex items-center justify-center h-8 w-8 rounded-lg bg-indigo-600">
          <Crosshair className="h-4 w-4 text-white" />
        </div>
        <span className="font-bold text-white text-base tracking-tight">MarketSniper</span>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {navItems.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                isActive
                  ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-600/30'
                  : 'text-zinc-400 hover:bg-zinc-800 hover:text-white'
              )
            }
          >
            <Icon className="h-4 w-4 flex-shrink-0" />
            {label}
          </NavLink>
        ))}
      </nav>

      {/* Footer */}
      <div className="px-5 py-4 border-t border-zinc-800">
        <p className="text-xs text-zinc-600">MarketSniper v1.0</p>
      </div>
    </aside>
  );
}
