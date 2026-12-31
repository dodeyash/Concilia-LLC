import type { NextConfig } from "next";
import path from "node:path";

const nextConfig: NextConfig = {
  distDir: process.env.VERCEL ? ".next" : ".next-local",
  cacheComponents: true,
  partialPrefetching: true,
  env: {
    NEXT_PUBLIC_RECEIPT_UPLOAD_LIMIT_MB: process.env.VERCEL ? "4" : "10",
  },
  turbopack: {
    root: path.resolve(__dirname, "../.."),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
