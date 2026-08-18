import { AuthGate } from "@/components/AuthGate";
import { AdminView } from "@/components/AdminView";

export default function AdminPage() {
  return (
    <AuthGate>
      <AdminView />
    </AuthGate>
  );
}
