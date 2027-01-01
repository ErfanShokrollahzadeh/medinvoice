const upstream = process.env.API_ORIGIN || "http://127.0.0.1:8000";
export default {
  poweredByHeader: false,
  skipTrailingSlashRedirect: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: upstream + "/api/:path*/" }];
  },
};
