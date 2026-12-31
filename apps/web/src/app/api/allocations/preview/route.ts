const coreApiUrl = process.env.CORE_API_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  try {
    const response = await fetch(`${coreApiUrl}/api/v1/allocations/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: await request.text(),
      cache: "no-store",
    });

    return new Response(await response.text(), {
      status: response.status,
      headers: { "Content-Type": "application/json" },
    });
  } catch {
    return Response.json(
      {
        detail:
          "The allocation service is unavailable. Start it with `make dev-api`.",
      },
      { status: 503 },
    );
  }
}
