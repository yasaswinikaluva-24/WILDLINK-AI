import { useEffect, useId, useMemo, useState } from "react";
import { ChevronDown, ChevronUp, Globe2, RotateCcw, Search } from "lucide-react";

import { wildlinkApi } from "../../api/client";
import { formatSpeciesName } from "../../utils/formatters";

export const EMPTY_GLOBAL_FILTERS = {
  continent_code: "",
  country_code: "",
  admin_region: "",
  district_name: "",
  park_name: "",
  corridor_name: "",
  species: "",
  date_from: "",
  date_to: "",
  search: "",
};

export function toGlobalApiParams(filters = EMPTY_GLOBAL_FILTERS) {
  const params = {};
  if (filters.continent_code) params.continent_code = filters.continent_code;
  if (filters.country_code) params.country_code = filters.country_code;
  if (filters.admin_region) params.admin_region = filters.admin_region;
  if (filters.district_name) params.district_name = filters.district_name;
  if (filters.park_name) params.park_name = filters.park_name;
  if (filters.corridor_name) params.corridor_name = filters.corridor_name;
  if (filters.species) params.species = filters.species;
  if (filters.date_from) params.date_from = `${filters.date_from}T00:00:00Z`;
  if (filters.date_to) params.date_to = `${filters.date_to}T23:59:59Z`;
  return params;
}

export function GlobalFilterBar({
  filters = EMPTY_GLOBAL_FILTERS,
  onChange,
  onReset,
  showHierarchyDetails = true,
  showSpecies = true,
  showDates = true,
  showSearch = false,
  defaultCollapsed = false,
  title = "Global Geographic & Ecological Scope",
}) {
  const panelId = useId();
  const [collapsed, setCollapsed] = useState(defaultCollapsed);
  const [options, setOptions] = useState({
    continents: [],
    countries: [],
    admin_regions: [],
    districts: [],
    parks: [],
    corridors: [],
    species: [],
  });

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    wildlinkApi
      .getCascadingFilters?.(
        {
          continent_code: filters.continent_code || undefined,
          country_code: filters.country_code || undefined,
          admin_region: filters.admin_region || undefined,
          district_name: filters.district_name || undefined,
          park_name: filters.park_name || undefined,
        },
        controller.signal
      )
      ?.then((data) => {
        if (active && data) {
          setOptions({
            continents: data.continents || [],
            countries: data.countries || [],
            admin_regions: data.admin_regions || [],
            districts: data.districts || [],
            parks: data.parks || [],
            corridors: data.corridors || [],
            species: data.species || [],
          });
        }
      })
      ?.catch(() => {
        // Leave existing dropdown state unchanged on abort or offline unit mock
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [
    filters.continent_code,
    filters.country_code,
    filters.admin_region,
    filters.district_name,
    filters.park_name,
  ]);

  const updateField = (key, value) => {
    const next = { ...filters, [key]: value };
    if (key === "continent_code") {
      next.country_code = "";
      next.admin_region = "";
      next.district_name = "";
      next.park_name = "";
      next.corridor_name = "";
    } else if (key === "country_code") {
      next.admin_region = "";
      next.district_name = "";
      next.park_name = "";
      next.corridor_name = "";
    } else if (key === "admin_region") {
      next.district_name = "";
      next.park_name = "";
      next.corridor_name = "";
    } else if (key === "district_name") {
      next.park_name = "";
      next.corridor_name = "";
    }
    onChange?.(next);
  };

  const activeSummaryItems = useMemo(() => {
    const items = [];
    if (filters.continent_code) {
      const matched = options.continents.find((c) => c.code === filters.continent_code);
      items.push(`Continent: ${matched ? matched.name : filters.continent_code}`);
    }
    if (filters.country_code) {
      const matched = options.countries.find((c) => c.iso_alpha3 === filters.country_code);
      items.push(
        `Country: ${matched ? `${matched.name} (${matched.iso_alpha3})` : filters.country_code}`
      );
    }
    if (filters.admin_region) items.push(`Region: ${filters.admin_region}`);
    if (filters.district_name) items.push(`District: ${filters.district_name}`);
    if (filters.park_name) items.push(`Park: ${filters.park_name}`);
    if (filters.corridor_name) items.push(`Corridor: ${filters.corridor_name}`);
    if (filters.species) items.push(`Species: ${formatSpeciesName(filters.species)}`);
    if (filters.date_from) items.push(`From: ${filters.date_from}`);
    if (filters.date_to) items.push(`To: ${filters.date_to}`);
    if (filters.search) items.push(`Query: ${filters.search}`);
    return items;
  }, [filters, options.continents, options.countries]);

  const hasActiveFilter = activeSummaryItems.length > 0;

  return (
    <section
      aria-label="Global cascading filters"
      className="min-w-0 rounded-2xl border border-moss-200 bg-white p-3.5 shadow-sm sm:p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-canopy-900">
          <Globe2 className="h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>{title}</span>
          {hasActiveFilter ? (
            <span className="rounded-full bg-emerald-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-800">
              {activeSummaryItems.length} active
            </span>
          ) : (
            <span className="rounded-full bg-moss-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              Global (All Regions)
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {hasActiveFilter && (
            <button
              type="button"
              onClick={() => {
                if (onReset) onReset();
                else onChange?.({ ...EMPTY_GLOBAL_FILTERS });
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-moss-200 bg-moss-50 px-2.5 py-1 text-[11px] font-semibold text-slate-700 transition hover:bg-moss-100"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              Reset Filters
            </button>
          )}
          <button
            type="button"
            aria-expanded={!collapsed}
            aria-controls={panelId}
            aria-label={collapsed ? "Expand global filters" : "Collapse global filters"}
            onClick={() => setCollapsed((prev) => !prev)}
            className="inline-flex items-center gap-1 rounded-lg border border-moss-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-canopy-900 transition hover:bg-moss-50 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          >
            {collapsed ? (
              <>
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Show Filters</span>
              </>
            ) : (
              <>
                <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Hide Filters</span>
              </>
            )}
          </button>
        </div>
      </div>

      {collapsed && (
        <div
          className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]"
          data-testid="collapsed-filter-summary"
        >
          {hasActiveFilter ? (
            activeSummaryItems.map((chip) => (
              <span
                key={chip}
                className="rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-medium text-emerald-900"
              >
                {chip}
              </span>
            ))
          ) : (
            <span className="text-slate-500">
              Showing global data across all continents, ISO countries, and monitored species.
            </span>
          )}
        </div>
      )}

      {!collapsed && (
        <div
          id={panelId}
          className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-5"
        >
          <select
            aria-label="Global Continent Filter"
            value={filters.continent_code}
            onChange={(e) => updateField("continent_code", e.target.value)}
            className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
          >
            <option value="">World (All Continents)</option>
            {options.continents.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name} ({c.code})
              </option>
            ))}
          </select>

          <select
            aria-label="Global Country Filter"
            value={filters.country_code}
            onChange={(e) => updateField("country_code", e.target.value)}
            className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
          >
            <option value="">All Countries (ISO 3166-1)</option>
            {options.countries.map((country) => (
              <option key={country.iso_alpha3} value={country.iso_alpha3}>
                {country.name} ({country.iso_alpha3})
                {country.has_telemetry ? " • Active" : ""}
              </option>
            ))}
          </select>

          {showHierarchyDetails && (
            <>
              <select
                aria-label="Administrative Region Filter"
                value={filters.admin_region}
                onChange={(e) => updateField("admin_region", e.target.value)}
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">All Regions / Provinces</option>
                {options.admin_regions.map((r) => (
                  <option key={r.name} value={r.name}>
                    {r.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="District or County Filter"
                value={filters.district_name}
                onChange={(e) => updateField("district_name", e.target.value)}
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">All Districts / Counties</option>
                {options.districts.map((d) => (
                  <option key={d.name} value={d.name}>
                    {d.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Park or Reserve Filter"
                value={filters.park_name}
                onChange={(e) => updateField("park_name", e.target.value)}
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">All Parks & Reserves</option>
                {options.parks.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Wildlife Corridor Filter"
                value={filters.corridor_name}
                onChange={(e) => updateField("corridor_name", e.target.value)}
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">All Wildlife Corridors</option>
                {options.corridors.map((cor) => (
                  <option key={cor.id} value={cor.corridor_name}>
                    {cor.code} · {cor.corridor_name}
                  </option>
                ))}
              </select>
            </>
          )}

          {showSpecies && (
            <select
              aria-label="Global Species Filter"
              value={filters.species}
              onChange={(e) => updateField("species", e.target.value)}
              className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
            >
              <option value="">All Species</option>
              {options.species.map((sp) => (
                <option key={sp.species_code} value={sp.species_code}>
                  {sp.common_name || formatSpeciesName(sp.species_code)}
                  {sp.observed_in_db ? " • Reported" : ""}
                </option>
              ))}
            </select>
          )}

          {showDates && (
            <>
              <input
                type="date"
                aria-label="Filter Date From"
                value={filters.date_from}
                onChange={(e) => updateField("date_from", e.target.value)}
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 font-mono text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
              />
              <input
                type="date"
                aria-label="Filter Date To"
                value={filters.date_to}
                onChange={(e) => updateField("date_to", e.target.value)}
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 font-mono text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
              />
            </>
          )}

          {showSearch && (
            <div className="relative min-w-0">
              <Search
                className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="text"
                aria-label="Search region or keyword"
                value={filters.search}
                onChange={(e) => updateField("search", e.target.value)}
                placeholder="Search species / corridor..."
                className="w-full min-w-0 rounded-xl border border-moss-200 bg-moss-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 focus:border-emerald-500 focus:outline-none"
              />
            </div>
          )}
        </div>
      )}
    </section>
  );
}
