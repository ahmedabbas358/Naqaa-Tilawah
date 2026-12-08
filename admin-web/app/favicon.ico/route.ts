export const dynamic = "force-static";

const ICON_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="16" fill="#0a3928" stroke="#d4af37" stroke-width="3"/>
  <path d="M18 46V27c0-9 6-15 14-18 8 3 14 9 14 18v19" fill="none" stroke="#d4af37" stroke-width="3" stroke-linecap="round"/>
  <line x1="24" y1="27" x2="24" y2="35" stroke="#e7ca6b" stroke-width="3.5" stroke-linecap="round"/>
  <line x1="32" y1="21" x2="32" y2="41" stroke="#e7ca6b" stroke-width="3.5" stroke-linecap="round"/>
  <line x1="40" y1="27" x2="40" y2="35" stroke="#e7ca6b" stroke-width="3.5" stroke-linecap="round"/>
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
