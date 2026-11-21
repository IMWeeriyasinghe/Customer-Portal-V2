import { AuthGate } from "@/components/AuthGate";
import { WhatsNewView } from "@/components/whats-new/WhatsNewView";

export default function WhatsNewPage() {
  return (
    <AuthGate>
      <WhatsNewView />
    </AuthGate>
  );
}
