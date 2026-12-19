import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The portal and the API share one origin, so the sign-in cookie can stay SameSite=Strict. In development this proxy
// does that; in production one web server must serve both.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: process.env.PORTAL_API_TARGET ?? 'http://127.0.0.1:8000' } },
  },
  test: { environment: 'jsdom', restoreMocks: true, testTimeout: 30_000 },
});
