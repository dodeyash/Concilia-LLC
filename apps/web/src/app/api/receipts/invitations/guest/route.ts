import { relayReceiptRequest } from "../../[receiptId]/relay";

export async function POST(request: Request) {
  return relayReceiptRequest(request, "invitations", "/guest");
}
