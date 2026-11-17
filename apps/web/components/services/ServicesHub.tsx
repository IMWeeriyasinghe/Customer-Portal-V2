"use client";

import Link from "next/link";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { clientServiceClientIds } from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { CLIENT_SERVICES, ServicesPageHeader } from "./servicesShared";

export function ServicesHub() {
  const { me, loading } = useMe();
  const available = CLIENT_SERVICES.filter((s) => clientServiceClientIds(me, s.key).length > 0);

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <ServicesPageHeader
        title="Client Services"
        intro="Resources and services Dijital Team provides for your organisation."
      />
      {loading && !me ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true">
          <SkeletonCard className="h-32" />
          <SkeletonCard className="h-32" />
        </div>
      ) : available.length === 0 ? (
        <EmptyState
          title="No client services are available for your account."
          subtitle="Client Services are available to users linked to a client organisation."
        />
      ) : (
        <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Available client services">
          {available.map((service) => {
            const clientCount = clientServiceClientIds(me, service.key).length;
            return (
              <li key={service.key}>
                <Link
                  href={service.href}
                  data-tour={`service-${service.key}`}
                  className="group flex h-full flex-col rounded-2xl border bg-white p-5 shadow-[0_1px_4px_rgba(15,23,42,.06)] transition hover:border-orange-300 hover:shadow-md focus-visible:outline-2"
                  style={{ borderColor: "var(--dt-border-base)" }}
                >
                  <span aria-hidden="true" className="text-2xl">
                    {service.icon}
                  </span>
                  <span className="mt-3 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                    {service.title}
                  </span>
                  <span className="mt-1 flex-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                    {service.description}
                  </span>
                  <span className="mt-4 text-sm font-medium" style={{ color: "var(--dt-brand-orange)" }}>
                    Open{clientCount > 1 ? ` · ${clientCount} clients` : ""}
                    <span aria-hidden="true"> →</span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
