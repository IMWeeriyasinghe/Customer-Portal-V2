import { AuthGate } from "@/components/AuthGate";
import { HelpCentre } from "@/components/help/HelpCentre";

export default function HelpPage() {
  return (
    <AuthGate>
      <HelpCentre />
    </AuthGate>
  );
}
