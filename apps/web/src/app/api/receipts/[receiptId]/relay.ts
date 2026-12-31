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
  const localRequest = development && localOrigin.test(origin) && localOrigin.test(new URL(request.url).origin);
  const publicGuest = action === "/guest" && isPublicGuestOrigin(origin);
  if (!localRequest && !publicGuest) {
    return development
      ? Response.json({ detail: "Open the local web app using localhost to continue." }, { status: 403 })
      : Response.json({ detail: "Not found." }, { status: 404 });
  }

  const coreUrl = process.env.CORE_API_URL ?? "http://127.0.0.1:8000";
  const contentType = request.headers.get("content-type");
  const upstream: RequestInit & { duplex: "half" } = {
    method: request.method,
    body: request.body,
    headers: contentType ? { "content-type": contentType } : undefined,
    duplex: "half",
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
      { detail: "The receipt API did not respond. Check that the Python API is running." },
      { status: 503 },
    );
  }
}
