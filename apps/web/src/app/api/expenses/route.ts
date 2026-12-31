import { NextRequest, NextResponse } from "next/server";

const API_URL =
  process.env.DRAFT_CORE_API_URL ??
  process.env.CORE_API_URL ??
  "http://127.0.0.1:8001";

async function relay(response: Response) {
  return new NextResponse(await response.text(), {
    status: response.status,
    headers: { "content-type": "application/json" },
  });
}

export async function GET() {
  try {
    return relay(
      await fetch(`${API_URL}/api/v1/expenses`, { cache: "no-store" }),
    );
  } catch {
    return NextResponse.json(
      { detail: "The draft Python API is not available on port 8001." },
      { status: 503 },
    );
  }
}

export async function POST(request: NextRequest) {
  try {
    return relay(
      await fetch(`${API_URL}/api/v1/expenses`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: await request.text(),
        cache: "no-store",
      }),
    );
  } catch {
    return NextResponse.json(
      { detail: "The draft Python API is not available on port 8001." },
      { status: 503 },
    );
  }
}
