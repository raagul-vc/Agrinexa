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
import MyTasks from "./pages/MyTasks";
import { ENABLE_MODULE_5 } from "./features";

function Guard({ children, roles }: { children: React.ReactNode; roles?: ("admin" | "field" | "agronomist")[] }) {
  const { user, ready, can } = useAuth();
  if (!ready) return <Spinner />;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !can(...roles)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

const MGR = ["agronomist", "admin"] as ("admin" | "field" | "agronomist")[];

/** Workers land on their task list; managers and admins on the overview. */
function HomeOrTasks() {
  const { user } = useAuth();
  return user?.role === "field" ? <Navigate to="/tasks" replace /> : <Home />;
}

function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Guard><EstateProvider><Shell /></EstateProvider></Guard>}>
        <Route index element={<HomeOrTasks />} />
        <Route path="tasks" element={<MyTasks />} />
        <Route path="map" element={<Guard roles={MGR}><EstateMap /></Guard>} />
        <Route path="modules" element={<Guard roles={MGR}><Overview /></Guard>} />
        <Route path="pollination" element={<Guard roles={MGR}><Dashboard /></Guard>} />
        <Route path="pollination/capture" element={<Guard roles={["field", "admin"]}><Capture /></Guard>} />
        <Route path="pollination/observations" element={<Observations />} />
        <Route path="pollination/observations/:id" element={<ObservationDetail />} />
        <Route path="pollination/census" element={<Census />} />
        <Route path="pollination/census/:id" element={<TagDetail />} />
        <Route path="pollination/review" element={<Guard roles={["agronomist", "admin"]}><Review /></Guard>} />
        <Route path="pollination/conditions" element={<Guard roles={MGR}><Conditions /></Guard>} />
        <Route path="pollination/report" element={<Guard roles={MGR}><Report /></Guard>} />
        <Route path="settings/estates" element={<Guard roles={MGR}><Estates /></Guard>} />
        <Route path="settings/users" element={<Guard roles={["admin"]}><Users /></Guard>} />
        <Route path="settings/models" element={<Guard roles={MGR}><Models /></Guard>} />
        <Route path="learning" element={<Guard roles={MGR}><LearningDashboard /></Guard>} />
        <Route path="simulator" element={<Guard roles={MGR}><SimulatorDashboard /></Guard>} />
        <Route path="inspection" element={<Guard roles={MGR}><InspectionDashboard /></Guard>} />
        {ENABLE_MODULE_5 && <Route path="network" element={<Guard roles={MGR}><NetworkDashboard /></Guard>} />}
        <Route path="report" element={<Guard roles={MGR}><ExecutiveReport /></Guard>} />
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
