/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  async redirects() {
    return [
      {
        source: "/districts/quarry_bay",
        destination: "/districts/taikoo",
        permanent: true,
      },
      {
        source: "/districts/kornhill",
        destination: "/districts/taikoo",
        permanent: true,
      },
    ];
  },
  async rewrites() {
    const internalApi =
      process.env.INTERNAL_API_URL || "http://127.0.0.1:8000";
    return [
      {
        source: "/api/:path*",
        destination: `${internalApi}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
