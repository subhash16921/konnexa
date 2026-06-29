/** @type {import('next').NextConfig} */
// P2: web telemetry + disposition UI + inbound ACW
const securityHeaders = [
  // Prevent MIME-type sniffing
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  // Block framing by any site (redundant with frame-ancestors in CSP, kept for older browsers)
  { key: 'X-Frame-Options', value: 'DENY' },
  // Limit referrer to origin only on cross-origin requests
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  // Disable browser features the app never uses
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(self), geolocation=()' },
  // Enforce HTTPS for 1 year (only meaningful once served over TLS — Container Apps ingress)
  { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' },
  {
    key: 'Content-Security-Policy',
    // Next.js hydration injects inline scripts; 'unsafe-inline' is required until nonces/strict-dynamic are wired up.
    // connect-src uses 'https: wss:' rather than explicit origins because:
    //   (a) NEXT_PUBLIC_API_URL varies per environment,
    //   (b) @twilio/voice-sdk connects to wss://*.twilio.com for WebRTC signalling.
    // worker-src blob: covers Twilio's AudioWorklet for in-browser microphone.
    // mediastream: in media-src allows getUserMedia (microphone) for WebRTC calls.
    value: [
      "default-src 'self'",
      "script-src 'self' 'unsafe-inline'",
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data: blob:",
      "font-src 'self'",
      "connect-src 'self' https: wss:",
      "media-src 'self' mediastream:",
      "worker-src 'self' blob:",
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

