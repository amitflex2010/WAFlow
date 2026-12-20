import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const api = "http://api:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5200,
    strictPort: true,
    proxy: { "/api": api, "/health": api },
  },
  test: { environment: "jsdom", setupFiles: "./src/test-setup.ts", testTimeout: 20000 },
});
