import { redirect } from "next/navigation";

interface Props {
  params: Promise<{ id: string }>;
}

export default async function MerchandiseRequestRedirect({ params }: Props) {
  const { id } = await params;
  redirect(`/admin?tab=merchandise&request=${encodeURIComponent(id)}`);
}
