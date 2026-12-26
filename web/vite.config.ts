import { copyFileSync, mkdirSync } from "node:fs";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";
import { IMAGE_PAGE, PAGES, SIGN_IN } from "./src/lib/pages";

/** Mỗi trang có thư mục riêng (`/live/index.html`), nên mở thẳng hay tải lại một trang con trên S3 vẫn được. Đường dẫn lạ nhận 404.html. */
const folders = (): Plugin => ({
  name: "rop-folders",
  apply: "build",
  closeBundle() {
    for (const p of [...PAGES, IMAGE_PAGE, SIGN_IN]) { mkdirSync(`out${p.href}`, { recursive: true }); copyFileSync("out/index.html", `out${p.href}index.html`); }
    copyFileSync("out/index.html", "out/404.html");
  },
});

const API = process.env.API_URL ?? "http://127.0.0.1:8000";

// Khi phát triển, Vite chuyển /api/* tới API nên trình duyệt chỉ thấy một nguồn, không cần CORS. Trên AWS việc này là của CloudFront hoặc API Gateway.
export default defineConfig({
  plugins: [react(), tailwindcss(), folders()],
  resolve: { alias: { "@": new URL("./src", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1") } },
  build: {
    outDir: "out", emptyOutDir: true,
    // Phần dùng chung gom vào một tệp, mỗi trang chỉ tải thêm tệp của nó. Không có CloudFront thì mỗi tệp là một lần gọi Lambda,
    // mà tài khoản mới chỉ chạy được 10 hàm cùng lúc: chia vụn thì mở trang bị từ chối vài tệp.
    rolldownOptions: { output: { codeSplitting: { groups: [{ name: "shared", minShareCount: 2 }] } } },
  },
  server: { host: "127.0.0.1", port: 3000, strictPort: true, proxy: { "/api": { target: API, changeOrigin: true, rewrite: (p) => p.replace(/^\/api/, "") } } },
});
