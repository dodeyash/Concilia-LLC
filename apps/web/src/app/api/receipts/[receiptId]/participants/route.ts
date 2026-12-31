import { relayReceiptRequest } from "../relay";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ receiptId: string }> },
) {
  const { receiptId } = await params;
  return relayReceiptRequest(request, receiptId, "/participants");
}
