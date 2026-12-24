import react from "@vitejs/plugin-react";
import path from "path";
import { defineConfig } from "vite";

const LIVE_SITE = "https://stock-app.tmp-r-9-u-y0.workers.dev";

export default defineConfig({
  plugins: [react()],
  base: "/",
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 3000,
    proxy: {
      "/stock-data": { target: LIVE_SITE, changeOrigin: true },
      "/favicon.svg": { target: LIVE_SITE, changeOrigin: true },
      "/api": { target: LIVE_SITE, changeOrigin: true },
    },
  },
  build: {
    outDir: path.resolve(__dirname, "dist/public"),
    emptyOutDir: true,
    assetsDir: "",
    rollupOptions: {
      input: path.resolve(__dirname, "signalforge.html"),
    },
  },
});
