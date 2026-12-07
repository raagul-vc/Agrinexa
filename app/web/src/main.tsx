import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "@fontsource-variable/inter";
import "./styles.css";
import EstateMap from "./pages/EstateMap";
import Home from "./pages/Home";
import { AuthProvider, EstateProvider, ToastProvider, useAuth } from "./state";
import Shell from "./Shell";
import { Spinner } from "./ui";
import Login from "./pages/Login";
import Overview from "./pages/Overview";
import ExecutiveReport from "./pages/ExecutiveReport";
import LearningDashboard from "./pages/learning/LearningDashboard";
import SimulatorDashboard from "./pages/simulator/SimulatorDashboard";
import InspectionDashboard from "./pages/inspection/InspectionDashboard";
import NetworkDashboard from "./pages/network/NetworkDashboard";
import Dashboard from "./pages/pollination/Dashboard";
import Capture from "./pages/pollination/Capture";
import Observations from "./pages/pollination/Observations";
import ObservationDetail from "./pages/pollination/ObservationDetail";
import Census from "./pages/pollination/Census";
import TagDetail from "./pages/pollination/TagDetail";
import Review from "./pages/pollination/Review";
import Conditions from "./pages/pollination/Conditions";
import Report from "./pages/pollination/Report";
import Estates from "./pages/settings/Estates";
import Users from "./pages/settings/Users";
import Models from "./pages/settings/Models";

function Guard({ children, roles }: { children: React.ReactNode; roles?: ("admin" | "field" | "agronomist")[] }) {
  const { user, ready, can } = useAuth();
  if (!ready) return <Spinner />;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !can(...roles)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Guard><EstateProvider><Shell /></EstateProvider></Guard>}>
        <Route index element={<Home />} />
        <Route path="map" element={<EstateMap />} />
        <Route path="modules" element={<Overview />} />
        <Route path="pollination" element={<Dashboard />} />
        <Route path="pollination/capture" element={<Guard roles={["field", "admin"]}><Capture /></Guard>} />
        <Route path="pollination/observations" element={<Observations />} />
        <Route path="pollination/observations/:id" element={<ObservationDetail />} />
        <Route path="pollination/census" element={<Census />} />
        <Route path="pollination/census/:id" element={<TagDetail />} />
        <Route path="pollination/review" element={<Guard roles={["agronomist", "admin"]}><Review /></Guard>} />
        <Route path="pollination/conditions" element={<Conditions />} />
        <Route path="pollination/report" element={<Report />} />
        <Route path="settings/estates" element={<Estates />} />
        <Route path="settings/users" element={<Guard roles={["admin"]}><Users /></Guard>} />
        <Route path="settings/models" element={<Models />} />
        <Route path="learning" element={<LearningDashboard />} />
        <Route path="simulator" element={<SimulatorDashboard />} />
        <Route path="inspection" element={<InspectionDashboard />} />
        <Route path="network" element={<NetworkDashboard />} />
        <Route path="report" element={<ExecutiveReport />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter><ToastProvider><AuthProvider><App /></AuthProvider></ToastProvider></BrowserRouter>
  </React.StrictMode>,
);
