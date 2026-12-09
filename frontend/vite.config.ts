import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const { RAG_API_ORIGIN = "http://127.0.0.1:4000" } = loadEnv(
    mode, ".", "RAG_",
  );

  return {
    plugins: [react()],
    server: {
      proxy: { "/v1/chat/completions": RAG_API_ORIGIN, "/api": RAG_API_ORIGIN, "/health": RAG_API_ORIGIN },
    },
  };
});
