/** @type {import('next').NextConfig} */
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  compress: true,
  eslint: { ignoreDuringBuilds: true },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(self)" },
        ],
      },
    ];
  },
  // Optional same-origin proxy. The browser normally calls the API directly
  // via NEXT_PUBLIC_API_URL; this rewrite exists for deployments that prefer a
  // single origin. NEXT_PUBLIC_API_URL must be set at *build* time for it.
  async rewrites() {
    return [{ source: "/api/proxy/:path*", destination: `${API}/api/v1/:path*` }];
  },
};

export default nextConfig;
