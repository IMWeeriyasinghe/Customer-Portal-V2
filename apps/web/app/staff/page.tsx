import { AuthGate } from "@/components/AuthGate";
import { StaffTable } from "@/components/StaffTable";

export default function StaffPage() {
  return (
    <AuthGate>
      <StaffTable />
    </AuthGate>
  );
}
