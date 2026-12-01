/** @type {import('next').NextConfig} */
const nextConfig = {
  // A self-contained server in .next/standalone: the production image copies
  // that and the static files, not node_modules.
  output: 'standalone',
  // Without this, Next.js takes the folder above as the root when it has a
  // lockfile, and puts server.js somewhere else.
  outputFileTracingRoot: __dirname,
};

module.exports = nextConfig;
