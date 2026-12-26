import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run dev` shows the site on this computer, with data from the live demo API.
const api = "https://d1p1k1aaguoxki.cloudfront.net";

export default defineConfig({
  plugins: [
    react(),
    {
      // The dev server puts styles inside the page, which the real site's security policy forbids.
      name: "relax-policy-in-dev",
      apply: "serve",
      transformIndexHtml: (html, page) =>
        page.server ? html.replace(/<meta\s+http-equiv="Content-Security-Policy"[^>]*>/, "") : html,
    },
  ],
  server: { proxy: { "/api": { target: api, changeOrigin: true } } },
  build: {
    target: "es2022",
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 700,
    rollupOptions: { input: ["index.html", "careers.html", "app.html", "about.html"] },
  },
});
