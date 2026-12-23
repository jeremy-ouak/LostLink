import { defineConfig } from "vite";

// Docker resolves the service name "backend". Running Vite locally uses localhost.
const backend = process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000";
export default defineConfig({
  server: {
    host: process.env.BACKEND_ORIGIN ? "0.0.0.0" : "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api/": { target: backend, timeout: 15000, proxyTimeout: 14000 } }
  }
});
