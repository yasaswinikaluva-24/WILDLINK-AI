import { useCallback, useRef, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { AppLayout } from "./components/layout/AppLayout";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DetectionLabPage } from "./pages/DetectionLabPage";
import { IncidentsPage } from "./pages/IncidentsPage";
import { MapPage } from "./pages/MapPage";
import { PreventionPage } from "./pages/PreventionPage";

const ROUTE_META = {
  "/": {
    title: "Conservation Operations Dashboard",
    subtitle: "Live incident metrics, corridor risk overview, and detection telemetry",
  },
  "/map": {
    title: "Interactive Wildlife Risk Map",
    subtitle: "Corridor risk levels, monitoring stations, incidents, and historical hotspots",
  },
  "/detections": {
    title: "YOLO Wildlife Detection Lab",
    subtitle: "Upload roadside camera imagery for animal detection, risk scoring, and alerts",
  },
  "/incidents": {
    title: "Wildlife Incident Management",
    subtitle: "Manual incident reporting, duplicate flagging, and verification review workflow",
  },
  "/analytics": {
    title: "Geospatial & Temporal Analytics",
    subtitle: "Historical trends, species distribution, lighting patterns, and risk factors",
  },
  "/prevention": {
    title: "Prevention Intelligence",
    subtitle: "Evidence-based collision prevention assessments & human-reviewed action tracking",
  },
};

function AppShell() {
  const location = useLocation();
  const [health, setHealth] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const refreshFnRef = useRef(null);

  const registerRefresh = useCallback((fn) => {
    refreshFnRef.current = fn;
  }, []);

  const handleRefresh = useCallback(async () => {
    if (!refreshFnRef.current) return;
    setRefreshing(true);
    try {
      await refreshFnRef.current();
    } finally {
      setRefreshing(false);
    }
  }, []);

  const meta = ROUTE_META[location.pathname] || ROUTE_META["/"];

  return (
    <AppLayout
      title={meta.title}
      subtitle={meta.subtitle}
      health={health}
      onRefresh={handleRefresh}
      refreshing={refreshing}
    >
      <Routes>
        <Route
          path="/"
          element={
            <DashboardPage
              onHealthUpdate={setHealth}
              registerRefresh={registerRefresh}
            />
          }
        />
        <Route
          path="/map"
          element={
            <MapPage onHealthUpdate={setHealth} registerRefresh={registerRefresh} />
          }
        />
        <Route
          path="/detections"
          element={
            <DetectionLabPage
              onHealthUpdate={setHealth}
              registerRefresh={registerRefresh}
            />
          }
        />
        <Route
          path="/incidents"
          element={
            <IncidentsPage
              onHealthUpdate={setHealth}
              registerRefresh={registerRefresh}
            />
          }
        />
        <Route
          path="/analytics"
          element={
            <AnalyticsPage
              onHealthUpdate={setHealth}
              registerRefresh={registerRefresh}
            />
          }
        />
        <Route
          path="/prevention"
          element={
            <PreventionPage
              onHealthUpdate={setHealth}
              registerRefresh={registerRefresh}
            />
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppLayout>
  );
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AppShell />
    </BrowserRouter>
  );
}
