import { AuthGate } from "@/components/AuthGate";
import { MerchandiseRequestView } from "@/components/services/MerchandiseRequestView";

export default function MerchandisePage() {
  return (
    <AuthGate>
      <MerchandiseRequestView />
    </AuthGate>
  );
}
