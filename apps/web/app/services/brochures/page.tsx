import { AuthGate } from "@/components/AuthGate";
import { BrochuresView } from "@/components/services/BrochuresView";

export default function BrochuresPage() {
  return (
    <AuthGate>
      <BrochuresView />
    </AuthGate>
  );
}
