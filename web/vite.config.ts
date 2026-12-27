import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // Pin the dev server to the loopback origin the docs and the demo CORS
  // allowlist name, so http://127.0.0.1:5173 is always the UI address
  // (Vite otherwise prints localhost, which may resolve differently).
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
  },
  test: {
    environment: "node",
  },
});
