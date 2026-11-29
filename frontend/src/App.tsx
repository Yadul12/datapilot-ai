import React, { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "@/components/Layout";
import { ExecutiveOverview } from "@/pages/ExecutiveOverview";
import { AIBusinessAnalyst } from "@/pages/AIBusinessAnalyst";
import { DataExplorer } from "@/pages/DataExplorer";
import { QueryHistoryPage } from "@/pages/QueryHistoryPage";
import { ReportsPage } from "@/pages/ReportsPage";
import { AdministrationPage } from "@/pages/AdministrationPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export const App: React.FC = () => {
  const [userRole, setUserRole] = useState<string>("executive");

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout userRole={userRole} setUserRole={setUserRole} />}>
            <Route index element={<ExecutiveOverview />} />
            <Route path="analyst" element={<AIBusinessAnalyst userRole={userRole} />} />
            <Route path="explorer" element={<DataExplorer userRole={userRole} />} />
            <Route path="history" element={<QueryHistoryPage />} />
            <Route path="reports" element={<ReportsPage />} />
            <Route path="admin" element={<AdministrationPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
};

export default App;
