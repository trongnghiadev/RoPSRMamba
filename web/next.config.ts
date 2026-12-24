import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

// Bản build là tệp tĩnh cho S3 + CloudFront, CloudFront sẽ chuyển /api/* tới API Gateway.
// Khi phát triển, máy chủ Next chuyển /api/* tới API_URL nên trình duyệt chỉ thấy một nguồn, không cần CORS.
export default function config(phase: string): NextConfig {
  const common: NextConfig = { reactStrictMode: true, trailingSlash: true, agentRules: false, experimental: { agentUpgrade: false } };
  if (phase !== PHASE_DEVELOPMENT_SERVER) return { ...common, output: "export" };
  const api = process.env.API_URL ?? "http://127.0.0.1:8000";
  common.experimental!.proxyClientMaxBodySize = "26mb";          // mặc định 10 MB sẽ cắt cụt ảnh lớn; ảnh tối đa 25 MB
  return { ...common, skipTrailingSlashRedirect: true, rewrites: async () => [{ source: "/api/:path*", destination: `${api}/:path*` }] };
}
