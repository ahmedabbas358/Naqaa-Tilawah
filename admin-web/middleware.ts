import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const BLOCKED_EXACT = new Set([
  "/.env",
  "/.env.local",
  "/.env.production",
  "/.git/config",
  "/.git/head",
  "/wp-login.php",
  "/xmlrpc.php",
]);

const BLOCKED_PREFIXES = [
  "/.git/",
  "/wp-admin",
  "/wp-includes",
  "/phpmyadmin",
  "/cgi-bin/",
];

export function middleware(request: NextRequest) {
  const path = request.nextUrl.pathname.toLowerCase();
  if (
    BLOCKED_EXACT.has(path) ||
    BLOCKED_PREFIXES.some((p) => path.startsWith(p)) ||
    path.endsWith(".php") ||
    path.endsWith(".env")
  ) {
    return new NextResponse("Forbidden", { status: 403 });
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|icon.svg).*)"],
};
