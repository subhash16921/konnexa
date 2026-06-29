/** @type {import('next').NextConfig} */

// API origin varies per environment — embedded at build time so CSP is precise.
const apiOrigin = (process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');

const securityHeaders = [
  // Prevent MIME-type sniffing
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  // Block framing by any site (redundant with frame-ancestors in CSP, kept for older browsers)
  { key: 'X-Frame-Options', value: 'DENY' },
  // Limit referrer to origin only on cross-origin requests
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  // Disable browser features the app never uses (microphone=(self) required for Twilio Voice SDK)
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(self), geolocation=()' },
  // Enforce HTTPS for 1 year (only meaningful once served over TLS — Container Apps ingress)
  { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' },
  {
    key: 'Content-Security-Policy',
    // script-src: 'unsafe-inline' is required for Next.js hydration until nonce/strict-dynamic is wired.
    // connect-src: enumerate explicit allowed origins instead of the broad 'https: wss:'.
    //   - apiOrigin: BFF API calls
    //   - *.twilio.com / *.chunderbird.com: Twilio Voice SDK WebRTC signalling + TURN
    //   - *.applicationinsights.azure.com / dc.services.visualstudio.com: App Insights telemetry
    // worker-src blob: covers Twilio's AudioWorklet for in-browser audio processing.
    // media-src mediastream: allows getUserMedia (microphone) for WebRTC calls.
    value: [
      "default-src 'self'",
      "script-src 'self' 'unsafe-inline'",
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data: blob:",
      "font-src 'self'",
      `connect-src 'self' ${apiOrigin} https://*.twilio.com wss://*.twilio.com https://*.chunderbird.com wss://*.chunderbird.com https://*.applicationinsights.azure.com https://dc.services.visualstudio.com`,
      "media-src 'self' mediastream:",
      "worker-src 'self' blob:",
      "object-src 'none'",
      "base-uri 'self'",
      "form-action 'self'",
      "frame-ancestors 'none'",
    ].join('; '),
  },
];

const nextConfig = {
  output: "standalone",
  async headers() {
    return [
      {
        // Apply to every route
        source: '/(.*)',
        headers: securityHeaders,
      },
    ];
  },
};

export default nextConfig;

