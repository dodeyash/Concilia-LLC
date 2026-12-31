import { hostPreviewAccess, requireHostPreviewAccess } from "@/lib/host-preview";

const localOrigin = /^https?:\/\/(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/;

function isPublicGuestOrigin(origin: string) {
  const publicAppUrl = process.env.SMS_PUBLIC_APP_URL;
  if (!publicAppUrl) return false;
  try {
    const publicUrl = new URL(publicAppUrl);
    return publicUrl.protocol === "https:" && origin === publicUrl.origin;
  } catch {
    return false;
  }
}

export async function relayReceiptRequest(
  request: Request,
  receiptId: string,
  action: "" | "/analysis" | "/review" | "/participants" | "/split" | "/invitations" | "/guest" | "/tracking" = "",
) {
  const origin = request.headers.get("origin") ?? "";
  const development = process.env.NODE_ENV === "development";
  const requestOrigin = new URL(request.url).origin;
  const localRequest = development && localOrigin.test(origin) && localOrigin.test(requestOrigin);
  const publicGuest = action === "/guest" && isPublicGuestOrigin(origin);
  const password = process.env.HOST_PREVIEW_PASSWORD;
  const backendToken = process.env.CORE_API_TOKEN;
  const coreUrl = (process.env.CORE_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const hosted = !development && password && backendToken && coreUrl.startsWith("https://");
  const host = request.headers.get("host");
  const sameHostedOrigin = host && (origin === `https://${host}`
    || (localOrigin.test(origin) && origin === `http://${host}`));
  if (hosted && !sameHostedOrigin) {
    return Response.json({ detail: "Open this form from the preview site." }, { status: 403 });
  }
  if (hosted && action !== "/guest" && !hostPreviewAccess(request.headers, password)) {
    return requireHostPreviewAccess();
  }
  if (!localRequest && !publicGuest && !hosted) {
    return development
      ? Response.json({ detail: "Open the local web app using localhost to continue." }, { status: 403 })
      : Response.json({ detail: "Not found." }, { status: 404 });
  }

  const contentType = request.headers.get("content-type");
  const headers = new Headers();
  if (contentType) headers.set("content-type", contentType);
  if (hosted) headers.set("authorization", `Bearer ${backendToken}`);

  const upstream: RequestInit & { duplex: "half" } = {
    method: request.method,
    body: request.body,
    headers,
    duplex: "half",
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.any([request.signal, AbortSignal.timeout(action ? 65_000 : 45_000)]),
  };

  try {
    const response = await fetch(
      `${coreUrl}/api/v1/receipts/${encodeURIComponent(receiptId)}${action}`,
      upstream,
    );
    return new Response(response.body, {
      status: response.status,
      headers: {
        "content-type": response.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch {
    return Response.json(
      { detail: hosted ? "The receipt API did not respond. Try again shortly."
        : "The receipt API did not respond. Check that the Python API is running." },
      { status: 503 },
    );
  }
}
