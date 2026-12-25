/// <reference types="vite/client" />
import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WorkbenchBoundary } from "./components/WorkbenchBoundary";
import HostedPreview from "./HostedPreview";
import "./styles.css";

const root = ReactDOM.createRoot(document.getElementById("root")!);
if (import.meta.env.MODE === "hosted-preview") {
  root.render(<HostedPreview />);
} else {
  const { default: App } = await import("./App");
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { staleTime: 10000, retry: 1, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });
  root.render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <WorkbenchBoundary><App /></WorkbenchBoundary>
      </QueryClientProvider>
    </React.StrictMode>,
  );
}
