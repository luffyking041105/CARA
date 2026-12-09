import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { DriverStateProvider } from './context/DriverStateContext';
import { EnvironmentStateProvider } from './context/EnvironmentStateContext';
import { ApiStatusProvider } from './context/ApiStatusContext';
import { LiveTwinProvider } from './context/LiveTwinContext';
import { CaraVoiceProvider } from './context/CaraVoiceContext';
import { AuthProvider } from './context/AuthContext';
import RequireAuth from './components/auth/RequireAuth';
import LoginPage from './pages/LoginPage';
import ProfilePage from './pages/ProfilePage';
import SettingsPage from './pages/SettingsPage';
import InsightsPage from './pages/InsightsPage';
import RecommendationsPage from './pages/RecommendationsPage';
import AssistantPage from './pages/AssistantPage';
import MainLayout from './components/layout/MainLayout';
import Overview from './pages/Overview';
import DriverTwinPage from './pages/DriverTwinPage';
import VehicleTwinPage from './pages/VehicleTwinPage';
import DecisionEnginePage from './pages/DecisionEnginePage';
import EnvironmentTwinPage from './pages/EnvironmentTwinPage';
import NotFoundPage from './pages/NotFoundPage';

export default function App() {
  return (
    <ApiStatusProvider>
    <AuthProvider>
    <DriverStateProvider>
      <EnvironmentStateProvider>
      <LiveTwinProvider>
      <BrowserRouter>
      {/* inside the router: CARA's voice guide opens screens while it talks */}
      <CaraVoiceProvider>
        <Routes>
          <Route path="login" element={<LoginPage />} />
          <Route element={<RequireAuth><MainLayout /></RequireAuth>}>
            <Route index element={<Overview />} />
            <Route path="overview" element={<Overview />} />
            <Route path="driver-twin" element={<DriverTwinPage />} />
            <Route path="vehicle-twin" element={<VehicleTwinPage />} />
            <Route path="decision-engine" element={<DecisionEnginePage />} />
            <Route path="env-twin" element={<EnvironmentTwinPage />} />
            <Route path="recommendations" element={<RecommendationsPage />} />
            <Route path="assistant" element={<AssistantPage />} />
            <Route path="insights" element={<InsightsPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </CaraVoiceProvider>
      </BrowserRouter>
      </LiveTwinProvider>
      </EnvironmentStateProvider>
    </DriverStateProvider>
    </AuthProvider>
    </ApiStatusProvider>
  );
}
