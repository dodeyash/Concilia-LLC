import { NextRequest, NextResponse } from "next/server";

const API_URL =
  process.env.DRAFT_CORE_API_URL ??
  process.env.CORE_API_URL ??
  "http://127.0.0.1:8001";

export async function POST(request: NextRequest) {
  try {
    const response = await fetch(`${API_URL}/api/v1/expenses/preview`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: await request.text(),
      cache: "no-store",
    });

    return new NextResponse(await response.text(), {
      status: response.status,
      headers: { "content-type": "application/json" },
    });
  } catch {
    return NextResponse.json(
      { detail: "The draft Python API is not available on port 8001." },
      { status: 503 },
    );
  }
}
