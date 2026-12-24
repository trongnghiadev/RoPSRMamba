import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: { alias: { "@": new URL(".", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1").replace(/\/$/, "") } },
  test: { environment: "jsdom", include: ["tests/**/*.test.{ts,tsx}"] },
});
