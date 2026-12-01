import { useState } from "react";
import { Header } from "./Header";
import { Sidebar } from "./Sidebar";

export function AppLayout({ title, subtitle, health, onRefresh, refreshing, children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);

  return (
    <div className="flex min-h-screen overflow-x-hidden bg-moss-50 text-slate-900">
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          title={title}
          subtitle={subtitle}
          health={health}
          onOpenMenu={() => setSidebarOpen(true)}
          onRefresh={onRefresh}
          refreshing={refreshing}
        />
        <main className="wildlink-fade-in mx-auto w-full max-w-7xl flex-1 px-3 py-4 sm:px-5 sm:py-5 lg:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
