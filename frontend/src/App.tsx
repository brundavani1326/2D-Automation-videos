import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ToastProvider } from "./components/ToastProvider";
import { StudioLayout } from "./layouts/StudioLayout";
import { DashboardPage } from "./pages/DashboardPage";
import { CreateCartoonPage } from "./pages/CreateCartoonPage";
import { StoryboardPage } from "./pages/StoryboardPage";
import { CharactersPage } from "./pages/CharactersPage";
import { BackgroundsPage } from "./pages/BackgroundsPage";
import { VoiceStudioPage } from "./pages/VoiceStudioPage";
import { GenerationStudioPage } from "./pages/GenerationStudioPage";
import { VideosPage } from "./pages/VideosPage";
import { AssetApprovalPage } from "./pages/AssetApprovalPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<StudioLayout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/create" element={<CreateCartoonPage />} />
        <Route path="/storyboard" element={<StoryboardPage />} />
        <Route path="/characters" element={<CharactersPage />} />
        <Route path="/backgrounds" element={<BackgroundsPage />} />
        <Route path="/voices" element={<VoiceStudioPage />} />
        <Route path="/generation" element={<GenerationStudioPage />} />
        <Route path="/videos" element={<VideosPage />} />
        <Route path="/approvals" element={<AssetApprovalPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <AppRoutes />
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
