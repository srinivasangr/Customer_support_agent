/**
 * Moonshine voice runs on WebAssembly threads, which browsers allow only on cross-origin isolated pages.
 * These headers apply to `next dev`. In production the CDN (CloudFront) sends the same two headers.
 */
const crossOriginIsolation = [
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Embedder-Policy", value: "credentialless" },
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: process.env.NODE_ENV === "production" ? "export" : undefined,
  images: { unoptimized: true },
  async headers() {
    return [{ source: "/:path*", headers: crossOriginIsolation }];
  },
};

export default nextConfig;
