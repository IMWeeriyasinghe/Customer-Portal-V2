import { AuthGate } from "@/components/AuthGate";
import { HelpManual } from "@/components/help/HelpManual";

export default function HelpPage() {
  return (
    <AuthGate>
      <HelpManual />
    </AuthGate>
  );
}
