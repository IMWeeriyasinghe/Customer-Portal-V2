import { AuthGate } from "@/components/AuthGate";
import { LeaveView } from "@/components/LeaveView";

export default function LeavePage() {
  return (
    <AuthGate>
      <LeaveView />
    </AuthGate>
  );
}
