import type { NextConfig } from "next";

/** The online version is plain files that play back a recording. Everything else needs the game server. */
const recorded = process.env.NEXT_PUBLIC_RECORDING === "1";

const config: NextConfig = {
  output: recorded ? "export" : "standalone",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
  outputFileTracingRoot: import.meta.dirname,
  turbopack: { root: import.meta.dirname },
  devIndicators: false,
  allowedDevOrigins: ["127.0.0.1"],
};

export default config;
