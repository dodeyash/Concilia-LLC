import { relayReceiptRequest } from "./relay";

export async function PUT(
  request: Request,
  { params }: { params: Promise<{ receiptId: string }> },
) {
  const { receiptId } = await params;
  return relayReceiptRequest(request, receiptId);
}

export async function DELETE(
  request: Request,
  { params }: { params: Promise<{ receiptId: string }> },
) {
  const { receiptId } = await params;
  return relayReceiptRequest(request, receiptId);
}
