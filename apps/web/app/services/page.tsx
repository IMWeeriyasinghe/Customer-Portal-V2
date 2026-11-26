import { AuthGate } from "@/components/AuthGate";
import { ServicesHub } from "@/components/services/ServicesHub";

export default function ServicesPage() {
  return (
    <AuthGate>
      <ServicesHub />
    </AuthGate>
  );
}
