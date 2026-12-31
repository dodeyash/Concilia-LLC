import { type NextRequest, NextResponse } from "next/server";

import {
  createHostPreviewSession,
  hostPreviewAccess,
  hostPreviewCookie,
  hostPreviewSessionSeconds,
  requireHostPreviewAccess,
} from "./lib/host-preview";

export function proxy(request: NextRequest) {
  const password = process.env.HOST_PREVIEW_PASSWORD;
  if (!password || process.env.NODE_ENV === "development"
    || request.nextUrl.pathname === "/api/receipts/invitations/guest") {
    return NextResponse.next();
  }
  const access = hostPreviewAccess(request.headers, password);
  if (!access) return requireHostPreviewAccess();

  const response = NextResponse.next();
  response.headers.set("cache-control", "private, no-store");
  if (access === "password") {
    response.cookies.set(hostPreviewCookie, createHostPreviewSession(password), {
      httpOnly: true,
      secure: true,
      sameSite: "lax",
      path: "/",
      maxAge: hostPreviewSessionSeconds,
    });
  }
  return response;
}

export const config = {
  matcher: ["/", "/splits/:path*", "/draft/:path*", "/api/receipts/:path*"],
};
