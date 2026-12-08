export const dynamic = "force-static";

const ICON_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <radialGradient id="g" cx="50%" cy="40%" r="65%">
      <stop offset="0%" stop-color="#17855B"/>
      <stop offset="55%" stop-color="#083222"/>
      <stop offset="100%" stop-color="#03120D"/>
    </radialGradient>
    <linearGradient id="gm" x1="15%" y1="5%" x2="85%" y2="95%">
      <stop offset="0%" stop-color="#FFF5D4"/>
      <stop offset="40%" stop-color="#EACA70"/>
      <stop offset="100%" stop-color="#9A7218"/>
    </linearGradient>
  </defs>
  <rect width="64" height="64" rx="16" fill="url(#g)" stroke="url(#gm)" stroke-width="2"/>
  <path d="M16 43V27c0-9.5 6.5-15.5 16-18.5 9.5 3 16 9 16 18.5v16" fill="#041911" fill-opacity="0.65" stroke="url(#gm)" stroke-width="2" stroke-linecap="round"/>
  <path d="M32.4 14.2a2.2 2.2 0 1 0 1.8 3.2 1.8 1.8 0 1 1-1.8-3.2z" fill="#F6E1A1"/>
  <g stroke-linecap="round" stroke-width="2.2">
    <line x1="22" y1="26" x2="22" y2="33" stroke="#3EE0A5"/>
    <line x1="27" y1="23" x2="27" y2="36" stroke="url(#gm)"/>
    <line x1="32" y1="20" x2="32" y2="39" stroke="url(#gm)"/>
    <line x1="37" y1="23" x2="37" y2="36" stroke="url(#gm)"/>
    <line x1="42" y1="26" x2="42" y2="33" stroke="#3EE0A5"/>
  </g>
  <path d="M13 45q9.5-3.5 19 4 9.5-7.5 19-4" fill="none" stroke="url(#gm)" stroke-width="2.2" stroke-linecap="round"/>
</svg>`;

export async function GET() {
  return new Response(ICON_SVG, {
    status: 200,
    headers: {
      "Content-Type": "image/svg+xml; charset=utf-8",
      "Cache-Control": "public, max-age=86400",
    },
  });
}
