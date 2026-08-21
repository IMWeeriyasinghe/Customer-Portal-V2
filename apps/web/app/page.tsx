import { AuthGate } from "@/components/AuthGate";
import { DashboardView } from "@/components/DashboardView 1";

export default function Home() {
  return (
    <AuthGate>
      <DashboardView />
    </AuthGate>
  );
}
