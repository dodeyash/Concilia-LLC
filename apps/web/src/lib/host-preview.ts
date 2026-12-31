import { createHash, createHmac, timingSafeEqual } from "node:crypto";

export const hostPreviewCookie = "splitdraft_preview";
export const hostPreviewSessionSeconds = 8 * 60 * 60;

function equal(left: string, right: string) {
  return timingSafeEqual(createHash("sha256").update(left).digest(), createHash("sha256").update(right).digest());
}

function sign(expires: string, password: string) {
  return createHmac("sha256", password).update(`splitdraft-host:${expires}`).digest("base64url");
}

export function hostPreviewAccess(headers: Headers, password: string) {
  const cookie = headers.get("cookie")?.split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${hostPreviewCookie}=`))
    ?.slice(hostPreviewCookie.length + 1);
  if (cookie) {
    const [expiry, signature, extra] = cookie.split(".");
    if (!extra && signature && /^\d{10}$/.test(expiry)
      && Number(expiry) > Date.now() / 1000 && equal(signature, sign(expiry, password))) {
      return "session";
    }
  }
  const expected = "Basic " + Buffer.from(`preview:${password}`).toString("base64");
  return equal(headers.get("authorization") ?? "", expected) ? "password" : null;
}

export function createHostPreviewSession(password: string) {
  const expiry = String(Math.floor(Date.now() / 1000) + hostPreviewSessionSeconds);
  return `${expiry}.${sign(expiry, password)}`;
}

export function requireHostPreviewAccess() {
  return new Response("Sign in to open the SplitDraft host preview.", {
    status: 401,
    headers: {
      "www-authenticate": 'Basic realm="SplitDraft host preview", charset="UTF-8"',
      "cache-control": "private, no-store",
    },
  });
}
