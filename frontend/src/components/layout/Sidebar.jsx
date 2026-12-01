import {
  Activity,
  BarChart3,
  Camera,
  ClipboardList,
  Compass,
  LayoutDashboard,
  MapPin,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { NavLink } from "react-router-dom";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/map", label: "Interactive Map", icon: MapPin },
  { to: "/detections", label: "Detection Lab", icon: Camera },
  { to: "/incidents", label: "Incidents & Review", icon: ClipboardList },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/prevention", label: "Prevention Intel", icon: ShieldCheck },
];

export function Sidebar({ isOpen, onClose }) {
  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-canopy-950/60 backdrop-blur-sm lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 shrink-0 flex-col bg-canopy-900 text-emerald-50 shadow-xl transition-transform duration-200 lg:static lg:translate-x-0 ${
          isOpen ? "translate-x-0" : "-translate-x-full"
        }`}
        aria-label="Primary Navigation"
      >
        <div className="flex items-center justify-between border-b border-canopy-700/80 px-5 py-5">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/20 ring-1 ring-emerald-400/40">
              <Compass className="h-5 w-5 text-emerald-300" aria-hidden="true" />
            </div>
            <div>
              <span className="block text-sm font-bold tracking-wide text-white">
                WILDLINK AI
              </span>
              <span className="block text-[11px] font-medium text-emerald-300/80">
                Conservation &amp; Road Safety
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-emerald-200 hover:bg-canopy-800 lg:hidden"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1.5 px-3 py-5">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={onClose}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-emerald-500/20 text-white ring-1 ring-emerald-400/30"
                    : "text-emerald-100/75 hover:bg-canopy-800/80 hover:text-white"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0 text-emerald-300" aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-canopy-700/80 p-4">
          <div className="rounded-xl bg-canopy-800/80 p-3.5 text-xs text-emerald-100/85">
            <div className="flex items-center gap-2 font-semibold text-emerald-300">
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
              <span>Honest AI Guardrails</span>
            </div>
            <p className="mt-1.5 leading-relaxed text-emerald-100/70">
              Synthetic development data &amp; unverified reports are labelled separately from
              verified field incidents.
            </p>
            <div className="mt-2.5 flex items-center gap-1.5 text-[11px] text-emerald-300/80">
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Modules 1–6 Connected</span>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
}
