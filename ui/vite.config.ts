import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `corpus serve` serves the built page at `/` and its files under
// `/app/assets/`. Git does not hold the build output (ADR-0014).
export default defineConfig({
  base: "/app/",
  plugins: [react()],
  build: {
    outDir: "../src/email_to_disk/serve/static/app",
    emptyOutDir: true,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    coverage: {
      provider: "v8",
      reporter: ["lcov", "text-summary"],
      reportsDirectory: "../build/coverage/ui",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/test-setup.ts", "src/main.tsx"],
    },
  },
});
